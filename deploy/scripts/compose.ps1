# Run docker compose for the production stack with the right project, file and env file.
#   .\deploy\scripts\compose.ps1 up -d --build
#   .\deploy\scripts\compose.ps1 ps
#   .\deploy\scripts\compose.ps1 logs -f api
. "$PSScriptRoot\_common.ps1"
Assert-EnvFile
Invoke-Compose @args
exit $LASTEXITCODE
