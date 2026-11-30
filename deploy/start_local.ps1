# Start all 6 Option-2 Per-Enterprise FastAPI Services (8000-8005) + Streamlit Portal (8501)
param(
    [int]$PortalPort = 8501
)

$ErrorActionPreference = "Stop"
$services = @(
    @{ Name = "Orchestrator"; Module = "src.api.orchestrator_app:app"; Port = 8000 },
    @{ Name = "AgroFarm";     Module = "src.api.agrofarm_app:app";     Port = 8001 },
    @{ Name = "Koperasi";     Module = "src.api.koperasi_app:app";     Port = 8002 },
    @{ Name = "FreshFood";    Module = "src.api.freshfood_app:app";    Port = 8003 },
    @{ Name = "ColdChain";    Module = "src.api.coldchain_app:app";    Port = 8004 },
    @{ Name = "SuperMart";    Module = "src.api.supermart_app:app";    Port = 8005 }
)

$procs = @()
foreach ($svc in $services) {
    Write-Host "Starting $($svc.Name) API on http://127.0.0.1:$($svc.Port) ..." -ForegroundColor Cyan
    $p = Start-Process -FilePath "python" -ArgumentList "-m", "uvicorn", $svc.Module, "--host", "127.0.0.1", "--port", "$($svc.Port)" -PassThru -WindowStyle Hidden
    $procs += @{ Spec = $svc; Proc = $p }
}

foreach ($entry in $procs) {
    $port = $entry.Spec.Port
    $ready = $false
    for ($i = 0; $i -lt 90; $i++) {
        try {
            $resp = Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/v1/health" -TimeoutSec 2
            if ($resp.status -eq "healthy") {
                Write-Host "  [OK] $($entry.Spec.Name) (:$port) — companies: $($resp.companies_served -join ', ')" -ForegroundColor Green
                $ready = $true
                break
            }
        } catch {}
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) {
        Write-Warning "$($entry.Spec.Name) on port $port did not become ready in time."
    }
}

Write-Host "Starting Streamlit Portal on http://localhost:$PortalPort ..." -ForegroundColor Green
python -m streamlit run src/portal/app.py --server.port $PortalPort --server.headless true --browser.gatherUsageStats false
