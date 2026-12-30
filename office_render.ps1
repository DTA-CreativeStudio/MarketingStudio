# Render only synthetic, local ONLYOFFICE proofs using Windows' independent PDF decoder.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] | Out-Null
[Windows.Data.Pdf.PdfDocument,Windows.Data.Pdf,ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime] | Out-Null
function Wait-OfficeOperation($Operation, $ResultType) {
    $method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
    $task = $method.MakeGenericMethod($ResultType).Invoke($null,@($Operation))
    return $task.GetAwaiter().GetResult()
}
$root=(Resolve-Path '.local/office-check').Path
foreach($ext in @('docx','pptx')) {
    $file=Wait-OfficeOperation ([Windows.Storage.StorageFile]::GetFileFromPathAsync("$root\$ext.pdf")) ([Windows.Storage.StorageFile])
    $pdf=Wait-OfficeOperation ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
    for ($i=0; $i -lt $pdf.PageCount; $i++) {
        $page=$pdf.GetPage($i)
        $stream=New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
        try {
            $render = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and -not $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1
            $render.Invoke($null,@($page.RenderToStreamAsync($stream))).Wait()
            $stream.Seek(0)
            $out=[IO.File]::Create("$root\$ext-$i.png")
            try { [IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream).CopyTo($out) } finally { $out.Dispose() }
        } finally { $stream.Dispose(); $page.Dispose() }
    }
    Write-Output "$ext rendered $($pdf.PageCount)"
}
