param([string]$OutputDir, [string]$Python='python', [switch]$AllowPaid, [switch]$LegacyV2)
$ErrorActionPreference='Stop'
Push-Location (Resolve-Path "$PSScriptRoot\..\..\..")
try {
    if(!$OutputDir){ $OutputDir="quality\reports\eval100_$(Get-Date -Format yyyyMMdd_HHmmss)" }
    $env:EVAL_REPORT_DIR=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDir)
    if(Test-Path $env:EVAL_REPORT_DIR){throw 'Use a fresh report directory'}
    $env:API_BASE_URL='http://127.0.0.1:8080/api/v1'
    $env:RAG_EVAL_DELAY_MS='60'
    $data=if($LegacyV2){'eval100'}else{'eval'}
    & $Python -X utf8 -B quality/evals/eval100/validate.py $data
    if($LASTEXITCODE){throw 'Invalid fixtures'}
    if(!$AllowPaid){Write-Output 'Offline validation only. Full evaluation requires -AllowPaid.'; return}
    $catalog=Invoke-RestMethod "$env:API_BASE_URL/products?page_size=100"
    $expected=Get-Content quality/data/$data/rag_recall_cases.jsonl -Encoding UTF8 | ConvertFrom-Json | ForEach-Object {$_.metadata.product_id} | Sort-Object -Unique
    if($catalog.total -ne 100 -or (Compare-Object $expected $catalog.items.productId)){throw 'Wrong catalog'}
    foreach($suite in 'intent_cases','non_guide_intent_cases','rag_recall_cases','image_search_cases','agent_e2e_queries','agent_e2e_20_scenarios','memory_retrieval_cases','agent_no_inventory_cases'){
        $env:EVAL_RUN_ID=$suite
        $src="quality/data/$data/$suite.jsonl"
        if($suite -like '*intent_cases'){node quality/evals/run_intent_eval.mjs $src}
        elseif($suite -eq 'rag_recall_cases'){node quality/evals/run_rag_recall_eval.mjs $src}
        else {node quality/evals/eval100/check.mjs $suite $data}
        if(!(Test-Path "$env:EVAL_REPORT_DIR\$suite\*.json")){throw "Missing report for $suite"}
    }
    node quality/evals/eval100/score.mjs $data
    if($LASTEXITCODE){throw 'Scoring failed'}
    Write-Output "$env:EVAL_REPORT_DIR\report.md"
} finally {Pop-Location}
