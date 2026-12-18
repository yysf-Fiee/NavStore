param(
    [Parameter(Position=0)]
    [string]$Wheel
)

$ErrorActionPreference = 'Stop'
$target = Join-Path $PSScriptRoot '.stage3-runtime'
$expected = '698D58F9EA5D5208BB06EE542678F3AA7921078B3BEE8783F7C3FB861910ECA6'
$filename = 'sqlcipher3-0.6.5-cp311-cp311-win_amd64.whl'
if ($Wheel) {
    $file = Get-Item -LiteralPath $Wheel
    if ($file.Name -ne $filename -or (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash -ne $expected) {
        throw "Expected the official Windows CPython 3.11 wheel $filename with matching SHA-256."
    }
    py -3.11 -m zipfile -e "$($file.FullName)" "$target"
} else {
    py -3.11 -m pip install --only-binary=:all: --no-deps --require-hashes --target "$target" -r (Join-Path $PSScriptRoot 'requirements-stage3.txt')
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Push-Location -LiteralPath $PSScriptRoot
try {
    py -3.11 -c "from private_data import cipher_driver; assert cipher_driver is not None; db=cipher_driver.connect(':memory:'); v=db.execute('PRAGMA cipher_version').fetchone(); assert v and v[0]; print('SQLCipher',v[0]); db.close()"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
