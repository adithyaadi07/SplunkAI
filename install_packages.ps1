# Install Python dependencies into the app's lib/ folder
# Run this from the splunk_chatbot/ directory BEFORE restarting Splunk

$AppDir   = Split-Path -Parent $MyInvocation.MyCommand.Path
$LibDir   = Join-Path $AppDir "lib"

Write-Host "Installing Python packages into: $LibDir" -ForegroundColor Cyan

# Use Splunk's bundled Python (edit path for your OS / Splunk version)
$SplunkPython = "C:\Program Files\Splunk\bin\python3.exe"
if (-not (Test-Path $SplunkPython)) {
    $SplunkPython = "python3"   # fallback to system Python
}

& $SplunkPython -m pip install `
    --target $LibDir `
    --no-deps `
    openai `
    httpx `
    anyio `
    sniffio `
    pydantic `
    pydantic-core `
    distro `
    typing_extensions

Write-Host ""
Write-Host "Done. Restart Splunk for changes to take effect." -ForegroundColor Green
Write-Host "  > splunk restart" -ForegroundColor Yellow
