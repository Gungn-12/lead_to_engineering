#include "pinctrl.h"
#include "i2c.h"
#include "spi.h"
#include "gpio.h"
#include "soc_osal.h"
#include "osal_semaphore.h"
#include "app_init.h"
#include "watchdog.h"
#include "los_tick.h"
#include "systick.h"
#include "hal_spi_v151_regs_op.h"

#ifndef GPIO_INTERRUPT_FALLING_EDGE
#define GPIO_INTERRUPT_FALLING_EDGE  0x00000002U  /* same value as in hal_gpio.h */
#endif

#define COLLECTOR_TASK_PRIO          22
#define COLLECTOR_TASK_STACK_SIZE    0x1800
#define STREAM_TASK_PRIO             23
#define STREAM_TASK_STACK_SIZE       0x1000
#define STREAM_QUEUE_DEPTH           4
#define STREAM_DIAGNOSTIC_INLINE     0
#define COLLECTOR_VERBOSE_DIAGNOSTICS 0
#define STARTUP_SLEEP_ONLY           0
#define STARTUP_BUSY_WAIT            0
#define STARTUP_DUAL_TASK_PROBE      1
#define SLEEP_MONITOR_TASK_PRIO      21
#define SLEEP_MONITOR_STACK_SIZE     0x1000
#define ICM_ADDRESS                  0x68
#define ICM_WHO_AM_I                 0xEA
#define MAG_ADDRESS                  0x0C
#define MAG_WHO_AM_I                 0x09
#define ADS_FRAME_BYTES              15
#define ADS_REGISTER_COUNT           24
#define ADS_SPI_TIMEOUT              100000
#define ADS_DRDY_TIMEOUT_MS          20
#define ADS_DRDY_SEM_TIMEOUT_MS      50
#define ADS_SPI_MIN_DIVIDER          2
#define ADS_SPI_MAX_DIVIDER          65534
#define ADS_CMD_RESET                0x06
#define ADS_CMD_START                0x08
#define ADS_CMD_SDATAC               0x11
#define ADS_CMD_RDATAC               0x10
#define ADS_CONFIG1_HR_500_SPS       0x86
#define ADS_CONFIG3_INTERNAL_2V4     0xC0
#define ADS1294_ID                   0x90
#define STREAM_EMG_FS_HZ             500
#define STREAM_IMU_FS_HZ             100
#define STREAM_FLEX_FS_HZ            50
#define STREAM_BLOCK_EMG_SAMPLES     40
#define STREAM_BLOCK_IMU_SAMPLES     8
#define STREAM_BLOCK_FLEX_SAMPLES    4
#define STREAM_HEADER_BYTES          48
#define STREAM_CRC_BYTES             2
#define STREAM_BINARY_MAX_BYTES      384
#define STREAM_BASE64_MAX_BYTES      520
#define STREAM_FLAG_EMG              0x01
#define STREAM_FLAG_IMU              0x02
#define STREAM_FLAG_FLEX             0x04
#define STREAM_FLAG_MAG              0x08

/* Full-duplex transfer: TX and RX lengths must match so every RX byte is
 * shifted by a real SCLK pulse and no command-phase data remains in the FIFO. */
static errcode_t collector_spi_transfer(const uint8_t *tx, uint8_t *rx, uint32_t length)
{
    if (tx == NULL || rx == NULL || length == 0) {
        return ERRCODE_INVALID_PARAM;
    }
    spi_xfer_data_t data = { 0 };
    data.tx_buff = (uint8_t *)tx;
    data.tx_bytes = length;
    data.rx_buff = rx;
    data.rx_bytes = length;

    uapi_gpio_set_val(GPIO_10, GPIO_LEVEL_LOW);
    osal_udelay(1);
    errcode_t ret = uapi_spi_master_writeread(SPI_BUS_0, &data, ADS_SPI_TIMEOUT);
    osal_udelay(2);
    uapi_gpio_set_val(GPIO_10, GPIO_LEVEL_HIGH);
    osal_udelay(2);
    return ret;
}

static errcode_t ads_command(uint8_t command)
{
    uint8_t rx = 0;
    return collector_spi_transfer(&command, &rx, 1);
}

static errcode_t ads_read_registers(uint8_t address, uint8_t *values, uint8_t count)
{
    if (values == NULL || count == 0 || count > ADS_REGISTER_COUNT) {
        return ERRCODE_INVALID_PARAM;
    }
    uint8_t tx[ADS_REGISTER_COUNT + 2] = { 0 };
    uint8_t rx[ADS_REGISTER_COUNT + 2] = { 0 };
    tx[0] = 0x20 | address;
    tx[1] = count - 1;
    errcode_t ret = collector_spi_transfer(tx, rx, count + 2);
    if (ret == ERRCODE_SUCC) {
        for (uint32_t i = 0; i < count; i++) {
            values[i] = rx[i + 2];
        }
    }
    return ret;
}

static errcode_t ads_write_register(uint8_t address, uint8_t value)
{
    uint8_t tx[3] = { 0x40 | address, 0, value };
    uint8_t rx[3] = { 0 };
    return collector_spi_transfer(tx, rx, sizeof(tx));
}

static errcode_t ads_read_frame(uint8_t *frame)
{
    uint8_t tx[ADS_FRAME_BYTES] = { 0 };
    return collector_spi_transfer(tx, frame, ADS_FRAME_BYTES);
}

static uint16_t g_icm_address = ICM_ADDRESS;
static osal_semaphore g_drdy_sem;
static bool g_drdy_use_irq = false;

/* DRDY# falling edge: a new ADS1294 conversion is ready. Wakes the collector
 * task immediately instead of polling with the 10 ms system tick. */
static void collector_drdy_isr(pin_t pin, uintptr_t param)
{
    unused(pin);
    unused(param);
    osal_sem_up(&g_drdy_sem);
}

static errcode_t icm_write(uint8_t reg, uint8_t value)
{
    uint8_t tx[2] = { reg, value };
    i2c_data_t data = { 0 };
    data.send_buf = tx;
    data.send_len = sizeof(tx);
    return uapi_i2c_master_write(I2C_BUS_1, g_icm_address, &data);
}

static errcode_t icm_read(uint8_t reg, uint8_t *values, uint32_t count)
{
    i2c_data_t data = { 0 };
    data.send_buf = &reg;
    data.send_len = 1;
    data.receive_buf = values;
    data.receive_len = count;
    return uapi_i2c_master_writeread(I2C_BUS_1, g_icm_address, &data);
}

static errcode_t mag_write(uint8_t reg, uint8_t value)
{
    uint8_t tx[2] = { reg, value };
    i2c_data_t data = { 0 };
    data.send_buf = tx;
    data.send_len = sizeof(tx);
    return uapi_i2c_master_write(I2C_BUS_1, MAG_ADDRESS, &data);
}

static errcode_t mag_read(uint8_t reg, uint8_t *values, uint32_t count)
{
    i2c_data_t data = { 0 };
    data.send_buf = &reg;
    data.send_len = 1;
    data.receive_buf = values;
    data.receive_len = count;
    return uapi_i2c_master_writeread(I2C_BUS_1, MAG_ADDRESS, &data);
}

static int16_t big_endian_s16(const uint8_t *data)
{
    return (int16_t)(((uint16_t)data[0] << 8) | data[1]);
}

static int16_t little_endian_s16(const uint8_t *data)
{
    return (int16_t)(((uint16_t)data[1] << 8) | data[0]);
}

static int32_t big_endian_s24(const uint8_t *data)
{
    uint32_t value = ((uint32_t)data[0] << 16) | ((uint32_t)data[1] << 8) | data[2];
    if ((value & 0x800000) != 0) {
        value |= 0xFF000000;
    }
    return (int32_t)value;
}

/* SMB1 is a compact, line-safe transport for the existing 115200 bit/s
 * debug UART. Each line carries 80 ms of samples plus CRC16. The browser
 * expands raw ADC/IMU codes into physical units. */
static int32_t g_stream_emg[STREAM_BLOCK_EMG_SAMPLES];
static int16_t g_stream_imu[STREAM_BLOCK_IMU_SAMPLES][9];
static int32_t g_stream_flex[STREAM_BLOCK_FLEX_SAMPLES];
static uint16_t g_stream_emg_count = 0;
static uint16_t g_stream_imu_count = 0;
static uint16_t g_stream_flex_count = 0;
static uint32_t g_stream_block_seq = 0;
static uint64_t g_stream_block_t0_us = 0;
static uint32_t g_stream_dropped_blocks = 0;
static bool g_stream_imu_valid = true;
static bool g_stream_mag_valid = true;
static osal_semaphore g_stream_ready_sem;
static char g_stream_lines[STREAM_QUEUE_DEPTH][STREAM_BASE64_MAX_BYTES];
static volatile uint8_t g_stream_queue_head = 0;
static volatile uint8_t g_stream_queue_tail = 0;
/* Bench counters only: read by the lower-priority output worker. All fields
 * are cumulative 32-bit values; no UART work is added to acquisition. */
static volatile uint32_t g_mag_attempts = 0;
static volatile uint32_t g_mag_ready = 0;
static volatile uint32_t g_mag_not_ready = 0;
static volatile uint32_t g_mag_overflow = 0;
static volatile uint32_t g_mag_i2c_errors = 0;
static volatile uint32_t g_mag_overrun = 0;
static volatile uint32_t g_mag_waits = 0;
static volatile uint32_t g_mag_recovered = 0;
static volatile uint32_t g_mag_dt_min = 0xffffffffU;
static volatile uint32_t g_mag_dt_max = 0;
static uint64_t g_mag_last_ready_us = 0;
static bool g_mag_needs_trigger = false;

static void stream_put_u16(uint8_t *buffer, uint32_t *offset, uint16_t value)
{
    buffer[(*offset)++] = (uint8_t)value;
    buffer[(*offset)++] = (uint8_t)(value >> 8);
}

static void stream_put_u32(uint8_t *buffer, uint32_t *offset, uint32_t value)
{
    for (uint32_t i = 0; i < 4; i++) {
        buffer[(*offset)++] = (uint8_t)(value >> (i * 8));
    }
}

static void stream_put_u64(uint8_t *buffer, uint32_t *offset, uint64_t value)
{
    for (uint32_t i = 0; i < 8; i++) {
        buffer[(*offset)++] = (uint8_t)(value >> (i * 8));
    }
}

static uint16_t stream_crc16(const uint8_t *buffer, uint32_t length)
{
    uint16_t crc = 0xFFFF;
    for (uint32_t i = 0; i < length; i++) {
        crc ^= (uint16_t)buffer[i] << 8;
        for (uint32_t bit = 0; bit < 8; bit++) {
            crc = (crc & 0x8000U) != 0 ? (uint16_t)((crc << 1) ^ 0x1021U) : (uint16_t)(crc << 1);
        }
    }
    return crc;
}

static uint32_t stream_base64_encode(const uint8_t *input, uint32_t length, char *output, uint32_t capacity)
{
    static const char alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    uint32_t required = ((length + 2) / 3) * 4 + 1;
    if (required > capacity) {
        return 0;
    }
    uint32_t in = 0;
    uint32_t out = 0;
    while (in < length) {
        uint32_t remaining = length - in;
        uint32_t value = (uint32_t)input[in++] << 16;
        if (remaining > 1) {
            value |= (uint32_t)input[in++] << 8;
        }
        if (remaining > 2) {
            value |= input[in++];
        }
        output[out++] = alphabet[(value >> 18) & 0x3F];
        output[out++] = alphabet[(value >> 12) & 0x3F];
        output[out++] = remaining > 1 ? alphabet[(value >> 6) & 0x3F] : '=';
        output[out++] = remaining > 2 ? alphabet[value & 0x3F] : '=';
    }
    output[out] = '\0';
    return out;
}

static void stream_reset_block(void)
{
    g_stream_emg_count = 0;
    g_stream_imu_count = 0;
    g_stream_flex_count = 0;
    g_stream_imu_valid = true;
    g_stream_mag_valid = true;
}

static void stream_drop_partial_block(void)
{
    if (g_stream_emg_count > 0) {
        g_stream_dropped_blocks++;
    }
    stream_reset_block();
}

static bool stream_queue_line(const char *line)
{
    if (STREAM_DIAGNOSTIC_INLINE) {
        osal_printk("SMB1:%s\r\n", line);
        return true;
    }
    uint8_t head = g_stream_queue_head;
    uint8_t next = (uint8_t)((head + 1U) % STREAM_QUEUE_DEPTH);
    if (next == g_stream_queue_tail) {
        return false;
    }
    uint32_t i = 0;
    do {
        g_stream_lines[head][i] = line[i];
    } while (line[i++] != '\0');
    g_stream_queue_head = next;
    osal_sem_up(&g_stream_ready_sem);
    return true;
}

/* UART transmission of one SMB1 line takes roughly 38 ms at 115200 bit/s.
 * Keep it out of the 500 Hz acquisition task so DRDY wakeups can preempt this
 * lower-priority worker instead of being coalesced while printk blocks. */
static void *stream_output_task(const char *arg)
{
    unused(arg);
    uint32_t output_blocks = 0;
    osal_printk("[DEBUG-startup] stream entered\r\n");
    while (1) {
        (void)osal_sem_down(&g_stream_ready_sem);
        while (g_stream_queue_tail != g_stream_queue_head) {
            uint8_t tail = g_stream_queue_tail;
            osal_printk("SMB1:%s\r\n", g_stream_lines[tail]);
            g_stream_queue_tail = (uint8_t)((tail + 1U) % STREAM_QUEUE_DEPTH);
            if (++output_blocks % 25U == 0) {
                osal_printk("[DEBUG-mag] attempts=%u ready=%u not_ready=%u overflow=%u i2c=%u overrun=%u dt_us=%u/%u waits=%u recovered=%u\r\n",
                    g_mag_attempts, g_mag_ready, g_mag_not_ready, g_mag_overflow,
                    g_mag_i2c_errors, g_mag_overrun, g_mag_dt_min, g_mag_dt_max,
                    g_mag_waits, g_mag_recovered);
            }
        }
    }
    return NULL;
}

static void stream_emit_block(uint32_t spi_errors, uint32_t imu_errors)
{
    uint8_t binary[STREAM_BINARY_MAX_BYTES] = { 0 };
    char encoded[STREAM_BASE64_MAX_BYTES] = { 0 };
    uint32_t offset = 0;
    uint16_t imu_count = g_stream_imu_valid ? g_stream_imu_count : 0;
    uint8_t flags = STREAM_FLAG_EMG | STREAM_FLAG_FLEX;
    if (imu_count == STREAM_BLOCK_IMU_SAMPLES) {
        flags |= STREAM_FLAG_IMU;
        if (g_stream_mag_valid) {
            flags |= STREAM_FLAG_MAG;
        }
    } else {
        imu_count = 0;
    }

    binary[offset++] = 1;
    binary[offset++] = flags;
    stream_put_u16(binary, &offset, g_stream_emg_count);
    stream_put_u16(binary, &offset, imu_count);
    stream_put_u16(binary, &offset, g_stream_flex_count);
    stream_put_u16(binary, &offset, STREAM_EMG_FS_HZ);
    stream_put_u16(binary, &offset, STREAM_IMU_FS_HZ);
    stream_put_u16(binary, &offset, STREAM_FLEX_FS_HZ);
    stream_put_u16(binary, &offset, 0);
    stream_put_u32(binary, &offset, g_stream_block_seq);
    stream_put_u32(binary, &offset, g_stream_block_seq / 5);
    stream_put_u32(binary, &offset, g_stream_block_seq / 10);
    stream_put_u64(binary, &offset, g_stream_block_t0_us);
    stream_put_u32(binary, &offset, spi_errors);
    stream_put_u32(binary, &offset, imu_errors);
    stream_put_u32(binary, &offset, g_stream_dropped_blocks);

    for (uint32_t i = 0; i < g_stream_emg_count; i++) {
        stream_put_u32(binary, &offset, (uint32_t)g_stream_emg[i]);
    }
    if (imu_count > 0) {
        uint32_t axes = (flags & STREAM_FLAG_MAG) != 0 ? 9 : 6;
        for (uint32_t i = 0; i < imu_count; i++) {
            for (uint32_t axis = 0; axis < axes; axis++) {
                stream_put_u16(binary, &offset, (uint16_t)g_stream_imu[i][axis]);
            }
        }
    }
    for (uint32_t i = 0; i < g_stream_flex_count; i++) {
        stream_put_u32(binary, &offset, (uint32_t)g_stream_flex[i]);
    }
    uint16_t crc = stream_crc16(binary, offset);
    stream_put_u16(binary, &offset, crc);
    if (offset > sizeof(binary) || stream_base64_encode(binary, offset, encoded, sizeof(encoded)) == 0) {
        g_stream_dropped_blocks++;
        stream_reset_block();
        return;
    }
    if (!stream_queue_line(encoded)) {
        g_stream_dropped_blocks++;
    }
    stream_reset_block();
}

static void stream_add_sample(uint32_t sequence, uint64_t timestamp_us, const uint8_t *frame,
    const uint8_t *imu, bool imu_valid, const uint8_t *mag, bool mag_valid,
    uint32_t spi_errors, uint32_t imu_errors)
{
    if (g_stream_emg_count == 0) {
        /* Keep every block aligned to the 100/50 Hz decimation boundaries. */
        if ((sequence % STREAM_BLOCK_EMG_SAMPLES) != 0) {
            return;
        }
        g_stream_block_seq = sequence;
        g_stream_block_t0_us = timestamp_us;
    }
    g_stream_emg[g_stream_emg_count++] = big_endian_s24(&frame[3]);
    if ((sequence % 5) == 0) {
        if (imu_valid && g_stream_imu_count < STREAM_BLOCK_IMU_SAMPLES) {
            for (uint32_t axis = 0; axis < 6; axis++) {
                g_stream_imu[g_stream_imu_count][axis] = big_endian_s16(&imu[axis * 2]);
            }
            if (mag_valid) {
                for (uint32_t axis = 0; axis < 3; axis++) {
                    g_stream_imu[g_stream_imu_count][axis + 6] = little_endian_s16(&mag[1 + axis * 2]);
                }
            } else {
                g_stream_mag_valid = false;
            }
            g_stream_imu_count++;
        } else {
            g_stream_imu_valid = false;
        }
    }
    if ((sequence % 10) == 0 && g_stream_flex_count < STREAM_BLOCK_FLEX_SAMPLES) {
        g_stream_flex[g_stream_flex_count++] = big_endian_s24(&frame[12]);
    }
    if (g_stream_emg_count == STREAM_BLOCK_EMG_SAMPLES) {
        stream_emit_block(spi_errors, imu_errors);
    }
}

static void collector_pin_init(void)
{
    uapi_pin_set_mode(GPIO_15, PIN_MODE_2);
    uapi_pin_set_mode(GPIO_16, PIN_MODE_2);
    uapi_pin_set_mode(GPIO_07, PIN_MODE_3);
    uapi_pin_set_mode(GPIO_09, PIN_MODE_3);
    uapi_pin_set_mode(GPIO_11, PIN_MODE_3);
    uapi_pin_set_mode(GPIO_10, HAL_PIO_FUNC_GPIO);
    uapi_pin_set_mode(GPIO_02, HAL_PIO_FUNC_GPIO);
    uapi_pin_set_mode(GPIO_00, HAL_PIO_FUNC_GPIO);
    uapi_gpio_init();
    uapi_gpio_set_dir(GPIO_10, GPIO_DIRECTION_OUTPUT);
    uapi_gpio_set_dir(GPIO_02, GPIO_DIRECTION_OUTPUT);
    uapi_gpio_set_dir(GPIO_00, GPIO_DIRECTION_INPUT);
    uapi_gpio_set_val(GPIO_10, GPIO_LEVEL_HIGH);
    uapi_gpio_set_val(GPIO_02, GPIO_LEVEL_LOW);
}

static bool icm_init(void)
{
    errcode_t ret = uapi_i2c_master_init(I2C_BUS_1, CONFIG_COLLECTOR_I2C_BAUDRATE, 0);
    osal_printk("[COLLECTOR] I2C1 init ret=0x%x\r\n", ret);
    if (ret != ERRCODE_SUCC) {
        return false;
    }
    osal_msleep(100);
    bool found = false;
    uint16_t addresses[2] = { 0x68, 0x69 };
    for (uint32_t i = 0; i < 2; i++) {
        uint8_t id = 0;
        uint8_t reg = 0;
        i2c_data_t data = { 0 };
        data.send_buf = &reg;
        data.send_len = 1;
        data.receive_buf = &id;
        data.receive_len = 1;
        ret = uapi_i2c_master_writeread(I2C_BUS_1, addresses[i], &data);
        osal_printk("[COLLECTOR] ICM addr=0x%02x WHO_AM_I=0x%02x expected=0xea ret=0x%x\r\n",
            addresses[i], id, ret);
        if (ret == ERRCODE_SUCC && id == ICM_WHO_AM_I) {
            g_icm_address = addresses[i];
            found = true;
        }
    }
    if (!found) {
        return false;
    }
    if (icm_write(0x06, 0x80) != ERRCODE_SUCC) {
        return false;
    }
    osal_msleep(100);
    if (icm_write(0x06, 0x01) != ERRCODE_SUCC || icm_write(0x07, 0x00) != ERRCODE_SUCC) {
        return false;
    }
    osal_msleep(10);
    return true;
}

static bool mag_init(void)
{
    /* ICM-20948 bypass exposes its internal AK09916 on the host I2C bus. */
    if (icm_write(0x0F, 0x02) != ERRCODE_SUCC) {
        return false;
    }
    osal_msleep(2);
    uint8_t id = 0;
    errcode_t ret = mag_read(0x01, &id, 1);
    osal_printk("[COLLECTOR] AK09916 WHO_AM_I=0x%02x expected=0x09 ret=0x%x\r\n", id, ret);
    if (ret != ERRCODE_SUCC || id != MAG_WHO_AM_I) {
        return false;
    }
    if (mag_write(0x32, 0x01) != ERRCODE_SUCC) {
        return false;
    }
    osal_msleep(2);
    /* Single measurement: TSM <= 8.2 ms (AK09916 datasheet, section 8.3).
     * Re-arm after each read, following the board's nominal 10 ms IMU cycle
     * instead of racing the independent continuous-mode oscillator. */
    return mag_write(0x31, 0x01) == ERRCODE_SUCC;
}

static errcode_t ads_spi_init(void)
{
    const uint32_t frequency = CONFIG_COLLECTOR_SPI_FREQUENCY_HZ;
    if (frequency == 0) {
        return ERRCODE_INVALID_PARAM;
    }
    uint32_t divider = (SPI_CLK_FREQ + frequency - 1) / frequency;
    if (divider < ADS_SPI_MIN_DIVIDER) {
        divider = ADS_SPI_MIN_DIVIDER;
    }
    if ((divider & 1U) != 0) {
        divider++;
    }
    if (divider > ADS_SPI_MAX_DIVIDER) {
        return ERRCODE_INVALID_PARAM;
    }

    spi_attr_t config = { 0 };
    spi_extra_attr_t extra = { 0 };
    config.is_slave = false;
    config.slave_num = 1;
    config.bus_clk = SPI_CLK_FREQ;
    config.freq_mhz = 1;
    config.clk_polarity = 0;
    config.clk_phase = 1;
    config.frame_format = 0;
    config.spi_frame_format = HAL_SPI_FRAME_FORMAT_STANDARD;
    config.frame_size = HAL_SPI_FRAME_SIZE_8;
    config.tmod = HAL_SPI_TRANS_MODE_TXRX;
    config.sste = 0;
    extra.qspi_param.wait_cycles = 0x10;
    errcode_t ret = uapi_spi_init(SPI_BUS_0, &config, &extra);
    if (ret != ERRCODE_SUCC) {
        return ret;
    }

    /* The public API accepts integer MHz only. Set BAUDR explicitly so the
     * requested frequency matches the real 32 MHz peripheral clock. */
    hal_spi_ssienr_set_ssi_en(SPI_BUS_0, 0);
    hal_spi_baudr_set_sckdv(SPI_BUS_0, divider);
    hal_spi_ssienr_set_ssi_en(SPI_BUS_0, 1);
    osal_printk("[COLLECTOR] SPI0 mode=1 clock=%u Hz divider=%u DRDY=%d\r\n",
        SPI_CLK_FREQ / divider, divider, uapi_gpio_get_val(GPIO_00));
    return ERRCODE_SUCC;
}

static bool ads_wait_for_drdy(uint32_t timeout_ms)
{
    for (uint32_t elapsed = 0; elapsed < timeout_ms; elapsed++) {
        if (uapi_gpio_get_val(GPIO_00) == GPIO_LEVEL_LOW) {
            return true;
        }
        osal_msleep(1);
    }
    return uapi_gpio_get_val(GPIO_00) == GPIO_LEVEL_LOW;
}

static bool ads_init(void)
{
    /* tPOR is 2^18 master clocks (about 128 ms with the internal oscillator). */
    osal_msleep(200);
    errcode_t ret = ads_spi_init();
    if (ret != ERRCODE_SUCC) {
        osal_printk("[COLLECTOR] SPI0 init failed ret=0x%x\r\n", ret);
        return false;
    }

    ret = ads_command(ADS_CMD_SDATAC);
    osal_udelay(4);
    if (ret == ERRCODE_SUCC) {
        ret = ads_command(ADS_CMD_RESET);
    }
    osal_msleep(2);
    /* RESET restores RDATAC mode, so SDATAC is required again before RREG. */
    if (ret == ERRCODE_SUCC) {
        ret = ads_command(ADS_CMD_SDATAC);
    }
    osal_udelay(4);

    uint8_t ids[3] = { 0 };
    errcode_t id_ret = ERRCODE_SUCC;
    for (uint32_t i = 0; i < 3; i++) {
        errcode_t read_ret = ads_read_registers(0x00, &ids[i], 1);
        if (read_ret != ERRCODE_SUCC) {
            id_ret = read_ret;
        }
        osal_msleep(2);
    }
    osal_printk("[COLLECTOR] ADS1294 reset ret=0x%x IDs=%02x %02x %02x read ret=0x%x DRDY=%d\r\n",
        ret, ids[0], ids[1], ids[2], id_ret, uapi_gpio_get_val(GPIO_00));
    if (ret != ERRCODE_SUCC || id_ret != ERRCODE_SUCC ||
        ids[0] != ADS1294_ID || ids[0] != ids[1] || ids[0] != ids[2]) {
        return false;
    }

    if (ads_write_register(0x03, ADS_CONFIG3_INTERNAL_2V4) != ERRCODE_SUCC ||
        ads_write_register(0x01, ADS_CONFIG1_HR_500_SPS) != ERRCODE_SUCC) {
        return false;
    }
    uint8_t registers[4] = { 0 };
    ret = ads_read_registers(0x00, registers, sizeof(registers));
    osal_printk("[COLLECTOR] ADS1294 ID/CFG1/CFG2/CFG3=%02x %02x %02x %02x ret=0x%x\r\n",
        registers[0], registers[1], registers[2], registers[3], ret);
    if (ret != ERRCODE_SUCC || registers[0] != ADS1294_ID ||
        registers[1] != ADS_CONFIG1_HR_500_SPS || registers[3] != ADS_CONFIG3_INTERNAL_2V4) {
        return false;
    }
    if (ads_command(ADS_CMD_RDATAC) != ERRCODE_SUCC) {
        return false;
    }

    /* Register the DRDY# falling-edge interrupt before conversions start. */
    if (osal_sem_binary_sem_init(&g_drdy_sem, 0) != OSAL_SUCCESS) {
        return false;
    }
    if (uapi_gpio_register_isr_func(GPIO_00, GPIO_INTERRUPT_FALLING_EDGE, collector_drdy_isr) == ERRCODE_SUCC) {
        g_drdy_use_irq = true;
    } else {
        osal_printk("[COLLECTOR] DRDY irq register failed, fallback to polling\r\n");
    }

    /* Use either the START pin or the START opcode, not both together. */
    uapi_gpio_set_val(GPIO_02, GPIO_LEVEL_HIGH);
    if (!ads_wait_for_drdy(ADS_DRDY_TIMEOUT_MS)) {
        osal_printk("[COLLECTOR] ADS1294 DRDY timeout after START\r\n");
        return false;
    }
    return true;
}

static void *sleep_monitor_task(const char *arg)
{
    unused(arg);
    uint32_t sequence = 0;
    osal_printk("[DEBUG-monitor] entered tick=%u\r\n", (uint32_t)LOS_TickCountGet());
    while (1) {
        uint32_t before = (uint32_t)LOS_TickCountGet();
        osal_printk("[DEBUG-monitor] before seq=%u tick=%u\r\n", sequence, before);
        osal_msleep(1000);
        osal_printk("[DEBUG-monitor] after seq=%u delta=%u sched_ns=%llu\r\n", sequence,
            (uint32_t)LOS_TickCountGet() - before, (unsigned long long)osal_sched_clock());
        sequence++;
    }
    return NULL;
}

static void *collector_task(const char *arg)
{
    unused(arg);
    osal_task *stream_task = NULL;
    osal_printk("[COLLECTOR] collector task entered\r\n");
    if (STARTUP_SLEEP_ONLY && STARTUP_DUAL_TASK_PROBE) {
        osal_task *monitor_task = NULL;
        osal_kthread_lock();
        monitor_task = osal_kthread_create((osal_kthread_handler)sleep_monitor_task, 0, "SleepMonitorTask",
            SLEEP_MONITOR_STACK_SIZE);
        if (monitor_task == NULL) {
            osal_kthread_unlock();
            osal_printk("[DEBUG-monitor] create failed\r\n");
            return NULL;
        }
        if (osal_kthread_set_priority(monitor_task, SLEEP_MONITOR_TASK_PRIO) != OSAL_SUCCESS) {
            osal_printk("[DEBUG-monitor] priority failed\r\n");
        }
        osal_kfree(monitor_task);
        osal_kthread_unlock();
        osal_printk("[DEBUG-monitor] configured prio=%u\r\n", SLEEP_MONITOR_TASK_PRIO);
    }
    if (!STREAM_DIAGNOSTIC_INLINE) {

    /* app_run callbacks execute before the LiteOS scheduler starts.  Creating
     * a semaphore from collector_entry can therefore stall the boot path.
     * Initialise the stream IPC and its worker here, after scheduling is live. */
    if (osal_sem_binary_sem_init(&g_stream_ready_sem, 0) != OSAL_SUCCESS) {
        osal_printk("[COLLECTOR] stream semaphore init failed\r\n");
        return NULL;
    }
    osal_printk("[COLLECTOR] stream semaphore ready\r\n");
    osal_kthread_lock();
    stream_task = osal_kthread_create((osal_kthread_handler)stream_output_task, 0, "StreamOutputTask",
        STREAM_TASK_STACK_SIZE);
    osal_printk("[DEBUG-startup] stream create returned\r\n");
    if (stream_task == NULL) {
        osal_kthread_unlock();
        osal_printk("[COLLECTOR] stream task creation failed\r\n");
        return NULL;
    }
    if (osal_kthread_set_priority(stream_task, STREAM_TASK_PRIO) != OSAL_SUCCESS) {
        osal_printk("[COLLECTOR] stream task priority failed\r\n");
    }
    osal_kfree(stream_task);
    osal_printk("[DEBUG-startup] stream configured\r\n");
    osal_kthread_unlock();

    osal_printk("[DEBUG-startup] before sleep\r\n");
    }
    uint32_t tick_before = (uint32_t)LOS_TickCountGet();
    for (uint32_t probe = 0; probe < 200; probe++) {
        osal_udelay(1000);
    }
    osal_printk("[DEBUG-tick] 200ms probe ticks=%u->%u\r\n", tick_before,
        (uint32_t)LOS_TickCountGet());
    if (STARTUP_BUSY_WAIT) {
        for (uint32_t wait = 0; wait < 100; wait++) {
            osal_udelay(1000);
        }
    } else {
        osal_msleep(100);
    }
    osal_printk("[DEBUG-startup] after %s\r\n", STARTUP_BUSY_WAIT ? "busy wait" : "sleep");
    if (STARTUP_SLEEP_ONLY) {
        uint32_t heartbeat = 0;
        while (1) {
            osal_printk("[DEBUG-heartbeat] seq=%u tick=%u sched_ns=%llu\r\n", heartbeat++,
                (uint32_t)LOS_TickCountGet(), (unsigned long long)osal_sched_clock());
            (void)uapi_watchdog_kick();
            if (STARTUP_BUSY_WAIT) {
                for (uint32_t wait = 0; wait < 1000; wait++) {
                    osal_udelay(1000);
                }
            } else {
                osal_msleep(1000);
            }
        }
    }
    osal_printk("\r\n[COLLECTOR] Smart muscle collector: ICM20948 + ADS1294, 500 SPS\r\n");
    collector_pin_init();
    bool imu_ok = false;
    bool mag_ok = false;
    for (uint32_t attempt = 1; attempt <= 3; attempt++) {
        if (attempt > 1) {
            errcode_t deinit_ret = uapi_i2c_deinit(I2C_BUS_1);
            osal_printk("[COLLECTOR] I2C init attempt=%u deinit ret=0x%x\r\n", attempt, deinit_ret);
            osal_msleep(100);
        }
        imu_ok = icm_init();
        mag_ok = imu_ok && mag_init();
        if (imu_ok && mag_ok) {
            break;
        }
    }
    bool adc_ok = ads_init();
    osal_printk("[COLLECTOR] Initialization IMU=%s MAG=%s ADC=%s; raw ADC uses gain=6, Vref=2.4V\r\n",
        imu_ok ? "OK" : "FAIL", mag_ok ? "OK" : "FAIL", adc_ok ? "OK" : "FAIL");

    uint32_t frames = 0;
    uint32_t errors = 0;
    uint32_t imu_errors = 0;
    uint32_t mag_not_ready = 0;
    uint32_t mag_overflow = 0;
    uint32_t total_spi_errors = 0;
    uint32_t total_imu_errors = 0;
    uint32_t sample_sequence = 0;
    uint8_t frame[ADS_FRAME_BYTES] = { 0 };
    uint8_t imu[12] = { 0 };
    uint8_t mag[9] = { 0 };
    errcode_t imu_ret = ERRCODE_FAIL;
    errcode_t mag_ret = ERRCODE_FAIL;
    uint64_t report_time = osal_sched_clock();
    uint64_t kick_time = report_time;
    while (1) {
        /* The chip watchdog (CWDT) expires after 15 s without a kick and
         * reboots the core through the NMI path; kick it every 100 ms. */
        uint64_t kick_now = osal_sched_clock();
        if (kick_now - kick_time >= 100000000ULL) {
            (void)uapi_watchdog_kick();
            kick_time = kick_now;
        }

        /* DRDY# interrupt mode wakes on each conversion; polling mode is the
         * fallback when the irq could not be registered. */
        bool ready = false;
        if (adc_ok && g_drdy_use_irq) {
            ready = (osal_sem_down_timeout(&g_drdy_sem, ADS_DRDY_SEM_TIMEOUT_MS) == OSAL_SUCCESS);
        } else if (adc_ok) {
            ready = (uapi_gpio_get_val(GPIO_00) == GPIO_LEVEL_LOW);
            if (!ready) {
                osal_msleep(1);
            }
        } else {
            osal_msleep(1);
        }

        if (ready) {
            errcode_t ret = ads_read_frame(frame);
            if (ret == ERRCODE_SUCC) {
                frames++;
                uint64_t sample_time_us = uapi_systick_get_us();
                bool imu_due = (sample_sequence % 5) == 0;
                if (imu_ok && imu_due) {
                    imu_ret = icm_read(0x2D, imu, sizeof(imu));
                    if (imu_ret != ERRCODE_SUCC) {
                        imu_errors++;
                        total_imu_errors++;
                    }
                }
                bool mag_valid = false;
                if (mag_ok && imu_due) {
                    g_mag_attempts++;
                    /* Reading data/ST2 clears DRDY. Do not consume a new
                     * conversion that arrives after an initial not-ready ST1. */
                    mag[8] = 0;
                    mag_ret = mag_read(0x10, mag, 1);
                    /* Bench phase test: allow a conversion close to the read
                     * boundary to finish. Never reuse an old field value.
                     * The 500 us bound must be checked against ADC throughput. */
                    if (mag_ret == ERRCODE_SUCC && (mag[0] & 0x01U) == 0) {
                        g_mag_waits++;
                        uint64_t wait_start = uapi_systick_get_us();
                        do {
                            mag_ret = mag_read(0x10, mag, 1);
                        } while (mag_ret == ERRCODE_SUCC && (mag[0] & 0x01U) == 0 &&
                            uapi_systick_get_us() - wait_start < 500U);
                        if (mag_ret == ERRCODE_SUCC && (mag[0] & 0x01U) != 0) { g_mag_recovered++; }
                    }
                    if (mag_ret == ERRCODE_SUCC && (mag[0] & 0x01U) != 0) {
                        mag_ret = mag_read(0x11, &mag[1], sizeof(mag) - 1);
                        if (mag_ret == ERRCODE_SUCC) { g_mag_needs_trigger = true; }
                    }
                    mag_valid = mag_ret == ERRCODE_SUCC && (mag[0] & 0x01U) != 0 && (mag[8] & 0x08U) == 0;
                    if (mag_valid) {
                        uint64_t read_us = uapi_systick_get_us();
                        if (g_mag_last_ready_us != 0) {
                            uint32_t dt = (uint32_t)(read_us - g_mag_last_ready_us);
                            if (dt < g_mag_dt_min) { g_mag_dt_min = dt; }
                            if (dt > g_mag_dt_max) { g_mag_dt_max = dt; }
                        }
                        g_mag_last_ready_us = read_us;
                        g_mag_ready++;
                        if ((mag[0] & 0x02U) != 0) { g_mag_overrun++; }
                    }
                    if (mag_ret != ERRCODE_SUCC) {
                        g_mag_i2c_errors++;
                        imu_errors++;
                        total_imu_errors++;
                    } else if ((mag[8] & 0x08U) != 0) {
                        g_mag_overflow++;
                        mag_overflow++;
                        imu_errors++;
                        total_imu_errors++;
                    } else if ((mag[0] & 0x01U) == 0) {
                        g_mag_not_ready++;
                        /* No new conversion since the previous read is a
                         * sampling-phase condition, not an I2C failure. */
                        mag_not_ready++;
                    }
                    if (g_mag_needs_trigger) {
                        if (mag_write(0x31, 0x01) == ERRCODE_SUCC) {
                            g_mag_needs_trigger = false;
                        } else {
                            /* Retain the completed sample, expose the failed
                             * next trigger, and retry at the next IMU cycle. */
                            g_mag_i2c_errors++;
                            imu_errors++;
                            total_imu_errors++;
                        }
                    }
                }
                stream_add_sample(sample_sequence, sample_time_us, frame, imu,
                    !imu_due || imu_ret == ERRCODE_SUCC, mag, !imu_due || mag_valid,
                    total_spi_errors, total_imu_errors);
            } else {
                errors++;
                total_spi_errors++;
                stream_drop_partial_block();
            }
            sample_sequence++;
        }

        uint64_t now = osal_sched_clock();
        if (now - report_time >= 1000000000ULL) {
            /* Synchronous UART logging here delays DRDY servicing. Keep
             * production diagnostics in SMB1; enable text only on the bench. */
            if (COLLECTOR_VERBOSE_DIAGNOSTICS) {
            if (adc_ok && frames > 0) {
                uint32_t rate = (uint32_t)(((uint64_t)frames * 1000000000ULL) / (now - report_time));
                osal_printk("[COLLECTOR] ADC_rate=%u frames=%u spi_err=%u imu_err=%u mag_not_ready=%u mag_overflow=%u status=%02x%02x%02x\r\n",
                    rate, frames, errors, imu_errors, mag_not_ready, mag_overflow, frame[0], frame[1], frame[2]);
                for (uint32_t channel = 0; channel < 4; channel++) {
                    int32_t raw = big_endian_s24(&frame[3 + channel * 3]);
                    int32_t uv = (int32_t)(((int64_t)raw * 400000) / 8388607);
                    osal_printk("[COLLECTOR] ADC CH%u raw=%ld approx_uV=%ld\r\n", channel + 1, raw, uv);
                }
                if (imu_ret == ERRCODE_SUCC) {
                    osal_printk("[COLLECTOR] IMU accel_mg=%d,%d,%d gyro_mdps=%d,%d,%d\r\n",
                        big_endian_s16(&imu[0]) * 1000 / 16384,
                        big_endian_s16(&imu[2]) * 1000 / 16384,
                        big_endian_s16(&imu[4]) * 1000 / 16384,
                        big_endian_s16(&imu[6]) * 1000 / 131,
                        big_endian_s16(&imu[8]) * 1000 / 131,
                        big_endian_s16(&imu[10]) * 1000 / 131);
                }
                if (mag_ret == ERRCODE_SUCC && (mag[0] & 0x01U) != 0) {
                    osal_printk("[COLLECTOR] MAG raw=%d,%d,%d (0.15 uT/LSB)\r\n",
                        little_endian_s16(&mag[1]), little_endian_s16(&mag[3]), little_endian_s16(&mag[5]));
                }
            } else {
                osal_printk("[COLLECTOR] Waiting: ADC=%d IMU=%d DRDY=%d frames=%u spi_err=%u imu_err=%u\r\n",
                    adc_ok, imu_ok, uapi_gpio_get_val(GPIO_00), frames, errors, imu_errors);
            }
            }
            frames = 0;
            errors = 0;
            imu_errors = 0;
            mag_not_ready = 0;
            mag_overflow = 0;
            report_time = now;
        }
    }
    return NULL;
}

static void collector_entry(void)
{
    osal_task *collector = NULL;
    osal_printk("[COLLECTOR] registering collector task\r\n");
    osal_kthread_lock();
    collector = osal_kthread_create((osal_kthread_handler)collector_task, 0, "CollectorTask",
        COLLECTOR_TASK_STACK_SIZE);
    if (collector == NULL) {
        osal_kthread_unlock();
        osal_printk("[COLLECTOR] collector task creation failed\r\n");
        return;
    }
    if (osal_kthread_set_priority(collector, COLLECTOR_TASK_PRIO) != OSAL_SUCCESS) {
        osal_printk("[COLLECTOR] collector task priority failed\r\n");
    }
    osal_kfree(collector);
    osal_kthread_unlock();
    osal_printk("[COLLECTOR] collector task registered\r\n");
}

app_run(collector_entry);
