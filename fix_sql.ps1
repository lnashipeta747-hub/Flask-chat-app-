# Fix the SQL query syntax
$files = Get-ChildItem -Path . -Recurse -Filter "*.py" -ErrorAction SilentlyContinue

foreach ($file in $files) {
    try {
        $content = Get-Content $file.FullName -Raw -ErrorAction Stop
        if ($content -match "table\\\\;") {
            Write-Host "Fixing: $($file.FullName)"
            $content = $content -replace "table\\\\;", 'table"'
            $content | Set-Content $file.FullName -NoNewline
        }
    }
    catch {
        Write-Warning "Could not process: $($file.FullName)"
    }
}
