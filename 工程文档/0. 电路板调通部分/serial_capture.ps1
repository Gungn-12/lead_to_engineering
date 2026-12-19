$port = New-Object System.IO.Ports.SerialPort COM6, 115200, None, 8, One
$port.ReadTimeout = 500
$port.NewLine = "`n"
$log = "C:\Users\Administrator\Desktop\lead_to_engineering\collector_serial.log"
$sw = New-Object System.IO.StreamWriter($log, $false, [System.Text.Encoding]::UTF8)
$sw.AutoFlush = $true
$start = Get-Date
try {
    $port.Open()
    $sw.WriteLine("==== capture start $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ====")
    while (((Get-Date) - $start).TotalSeconds -lt 600) {
        try {
            $line = $port.ReadLine()
            $sw.WriteLine($line)
        } catch [TimeoutException] {
        }
    }
} finally {
    $sw.WriteLine("==== capture end $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ====")
    $sw.Close()
    if ($port.IsOpen) { $port.Close() }
}
