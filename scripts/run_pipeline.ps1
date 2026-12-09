# Run one FinLake batch from the host. This does not depend on the Airflow
# container being able to see the Docker socket.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Batch = Get-Date -Format "yyyyMMddTHHmmss"
$AsOf = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ss")
Write-Host "FinLake batch $Batch at $AsOf"

$upOk = $false
foreach ($try in 1..3) {
    docker compose up -d --build
    if ($LASTEXITCODE -eq 0) { $upOk = $true; break }
    Write-Warning "docker compose up failed (attempt $try of 3). Retrying in 20 seconds."
    Start-Sleep -Seconds 20
}
if (-not $upOk) { throw "docker compose up failed" }

function Wait-Ready([string]$Name, [string[]]$Probe) {
    Write-Host "Waiting for $Name"
    for ($try = 1; $try -le 40; $try++) {
        & docker @Probe | Out-Null
        if ($LASTEXITCODE -eq 0) { return }
        Start-Sleep -Seconds 5
    }
    throw "$Name did not become ready"
}

Wait-Ready "tools" @("compose", "exec", "-T", "tools", "python", "-c", "import socket; socket.create_connection(('postgres', 5432), 5); socket.create_connection(('minio', 9000), 5)")
Wait-Ready "spark" @("compose", "exec", "-T", "spark", "python3", "-c", "print('ok')")

function Invoke-Tool([string]$Title, [string[]]$DockerArgs) {
    Write-Host ""
    Write-Host "==> $Title"
    & docker @DockerArgs
    if ($LASTEXITCODE -ne 0) { throw "$Title failed ($LASTEXITCODE)" }
}

$Tool = @("compose", "exec", "-T", "-e", "FINLAKE_BATCH_ID=$Batch", "-e", "FINLAKE_AS_OF=$AsOf", "tools")
$Spark = @("compose", "exec", "-T", "-e", "FINLAKE_BATCH_ID=$Batch", "-e", "FINLAKE_AS_OF=$AsOf", "-e", "PYTHONPATH=/opt/finlake/src", "spark", "/opt/spark/bin/spark-submit", "--master", "local[*]", "--driver-memory", "2g")

Invoke-Tool "generate source" ($Tool + @("python", "-m", "finlake.generate", "--mode", "auto"))
Invoke-Tool "bronze ingest" ($Spark + @("/opt/finlake/src/finlake/spark_jobs/bronze_ingest.py"))
Invoke-Tool "silver transform" ($Spark + @("/opt/finlake/src/finlake/spark_jobs/silver_transform.py"))
Invoke-Tool "publish warehouse" ($Spark + @("/opt/finlake/src/finlake/spark_jobs/publish_warehouse.py"))
Invoke-Tool "dbt build" ($Tool + @("dbt", "build", "--project-dir", "/opt/dbt/finlake", "--profiles-dir", "/opt/dbt", "--target", "dev"))
Invoke-Tool "register trino" ($Tool + @("python", "-m", "finlake.serve.register_trino"))
Invoke-Tool "reverse ETL" ($Tool + @("python", "-m", "finlake.serve.reverse_etl"))

Write-Host ""
Write-Host "==> Superset dashboard"
& docker compose exec -T -e SUPERSET_URL=http://superset:8088 tools python -m finlake.serve.bootstrap_superset
if ($LASTEXITCODE -ne 0) {
    Write-Warning "Superset bootstrap did not finish. Open http://localhost:8088 (admin/admin) and query the gold schema. The warehouse load itself succeeded."
}

Write-Host ""
Write-Host "Batch $Batch finished."
Write-Host "Airflow    http://localhost:8080   admin / admin"
Write-Host "Superset   http://localhost:8088   admin / admin"
Write-Host "MinIO      http://localhost:9001   finlake / finlakeadmin"
Write-Host "Trino      http://localhost:8082   user finlake"
Write-Host "Postgres   localhost:5432          finlake / finlake    databases finlake_oltp, finlake_dwh"
