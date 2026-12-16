param(
    [string]$ApiBase = "",
    [string]$DataRoot = "",
    [string]$OutputPath = "",
    [string]$TokenPath = "",
    [string]$ApiCaFile = "",
    [int]$Port = 9225,
    [string]$Python = "",
    [string]$ProfileDir = "",
    [string]$BrowserPath = "",
    [string]$StartUrl = "https://sf.taobao.com/list/50025969__2.htm",
    [int]$LoginWindowSeconds = 300,
    [switch]$UseSystemProxy
)
$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot 'project-environment.ps1')



. (Join-Path $PSScriptRoot "project-data-root.ps1")
$DataRoot = Resolve-CrowProjectDataRoot -RepoRoot (Join-Path $PSScriptRoot "..") -ExplicitRoot $DataRoot
. (Join-Path $PSScriptRoot "collection-api-origin.ps1")
. (Join-Path $PSScriptRoot "pc1-recovery-http.ps1")

function Resolve-ApiBase {
    $value = if ($ApiBase) {
        $ApiBase
    }
    elseif ((Get-CrowEnvironmentValue -Name 'CROW_COLLECTOR_API_BASE')) {
        (Get-CrowEnvironmentValue -Name 'CROW_COLLECTOR_API_BASE')
    }
    elseif ((Get-CrowEnvironmentValue -Name 'CROW_API_BASE_URL')) {
        (Get-CrowEnvironmentValue -Name 'CROW_API_BASE_URL')
    }
    else {
        ""
    }
    return (ConvertTo-CollectionApiOrigin $value) + "/api"
}

$apiBaseResolved = Resolve-ApiBase
if (-not $ApiCaFile) { $ApiCaFile = (Get-CrowEnvironmentValue -Name 'CROW_API_CA_FILE' -PathValue) }
if ($ApiCaFile -and -not (Test-Path -LiteralPath $ApiCaFile -PathType Leaf)) {
    throw "Collection API CA file is unavailable."
}

function Write-Utf8NoBomFile {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Content
    )
    $parent = Split-Path -Parent $Path
    if ($parent) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $temporaryPath = "$Path.$PID.$([guid]::NewGuid().ToString('N')).tmp"
    try {
        [System.IO.File]::WriteAllText($temporaryPath, $Content, $utf8NoBom)
        Move-Item -LiteralPath $temporaryPath -Destination $Path -Force
    }
    finally {
        Remove-Item -LiteralPath $temporaryPath -Force -ErrorAction SilentlyContinue
    }
}

function Write-WatcherReceipt {
    param(
        [ValidateSet("checking_control", "automatic_auth_not_allowed", "idle", "desktop_owned",
            "no_pc1_work", "claim_rejected", "waiting_for_auth_tab", "verifying",
            "verification_pending", "waiting_for_seed_auth", "publishing",
            "page_auth_pending", "page_unavailable", "detail_pending", "both_pending",
            "helper_error", "missing_result", "invalid_result", "probe_exit_zero",
            "stage_not_ready", "stage_changed", "control_unavailable",
            "publication_rejected", "snapshot_published")]
        [string]$Outcome,
        [switch]$ProbeOnly
    )
    # The launcher already owns a per-task local status path. Never use the
    # shared data root for this receipt or write URLs, IDs, or transport output.
    $launcherStatus = $env:CROW_BACKGROUND_TASK_STATUS_PATH
    if ($launcherStatus -notmatch '^C:[\\/]') { return }
    try {
        # Idle polls replace the current phase, never the last completed probe.
        $suffix = if ($ProbeOnly) { ".watcher.probe.json" } else { ".watcher.json" }
        $path = [IO.Path]::ChangeExtension($launcherStatus, $suffix)
        Write-Utf8NoBomFile -Path $path -Content (@{
            outcome = $Outcome
            updated_at = [DateTimeOffset]::UtcNow.ToString("o")
        } | ConvertTo-Json -Compress)
    }
    catch {
        # Diagnostics must not break authentication or mask its real result.
        Write-Warning "PC1 recovery diagnostics could not be written."
    }
}

function Get-WatcherProbeFailure {
    param([string[]]$Lines)
    # The helper prints one JSON object. Never persist its text or exception name.
    $results = @($Lines | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    if ($results.Count -eq 0) { return "missing_result" }
    if ($results.Count -ne 1 -or -not $results[0].TrimStart().StartsWith('{')) { return "invalid_result" }
    try { $result = $results[0] | ConvertFrom-Json -ErrorAction Stop }
    catch { return "invalid_result" }
    if ($result.ok -isnot [bool] -or $result.ok -or
        $result.official_snapshot_promoted -isnot [bool] -or $result.official_snapshot_promoted -or
        $result.error_type -isnot [string] -or [string]::IsNullOrWhiteSpace($result.error_type)) {
        return "invalid_result"
    }
    switch -CaseSensitive ($result.error_type) {
        'AuthPagePending' { return "page_auth_pending" }
        'AuthPageUnavailable' { return "page_unavailable" }
        'CookieHealthPending' {
            if ($result.blocking_scope -isnot [string]) { return "invalid_result" }
            switch -CaseSensitive ($result.blocking_scope) {
                'seed' { return "waiting_for_seed_auth" }
                'detail' { return "detail_pending" }
                'both' { return "both_pending" }
                default { return "invalid_result" }
            }
        }
        default { return "helper_error" }
    }
}

function Read-State {
    param([Parameter(Mandatory = $true)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        return $null
    }
    try {
        return Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    }
    catch {
        return $null
    }
}

function Write-State {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)]$State
    )
    $updatedAt = (Get-Date).ToUniversalTime().ToString("o")
    if ($State -is [System.Collections.IDictionary]) {
        $State["updated_at"] = $updatedAt
    }
    else {
        $State | Add-Member -NotePropertyName updated_at -NotePropertyValue $updatedAt -Force
    }
    Write-Utf8NoBomFile -Path $Path -Content ($State | ConvertTo-Json -Depth 6)
}

function Invoke-RecoveryRequest {
    param(
        [string]$Action = "status",
        $Body = $null
    )
    return Invoke-Pc1RecoveryApi -Python $Python -ApiBase $apiBaseResolved `
        -DataRoot $DataRoot -TokenPath $TokenPath -ApiCaFile $ApiCaFile `
        -Action $Action -Body $Body
}

function Get-CdpTabs {
    param([Parameter(Mandatory = $true)][string]$Endpoint)
    $uri = "$($Endpoint.TrimEnd('/'))/json/list"
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($null -ne $curl) {
        try {
            $payload = & $curl.Source `
                --silent `
                --show-error `
                --fail `
                --connect-timeout 2 `
                --max-time 3 `
                --noproxy "127.0.0.1,localhost" `
                $uri 2>$null
            if ($LASTEXITCODE -ne 0 -or -not $payload) {
                return @()
            }
            $parsed = [string]::Join("`n", @($payload)) | ConvertFrom-Json
            return $parsed
        }
        catch {
            return @()
        }
    }

    try {
        $request = [System.Net.HttpWebRequest]::Create($uri)
        $request.Proxy = $null
        $request.KeepAlive = $false
        $request.Timeout = 3000
        $request.ReadWriteTimeout = 3000
        $response = [System.Net.HttpWebResponse]$request.GetResponse()
        try {
            $stream = $response.GetResponseStream()
            $stream.ReadTimeout = 3000
            $reader = New-Object System.IO.StreamReader($stream)
            try {
                $parsed = $reader.ReadToEnd() | ConvertFrom-Json
                return $parsed
            }
            finally {
                $reader.Dispose()
            }
        }
        finally {
            $response.Close()
        }
    }
    catch {
        return @()
    }
}

function Test-Pc1AutomaticAuthAllowed {
    param($Recovery)
    # PowerShell compares "true", 1, and some arrays as truthy against $true.
    $allowed = $Recovery.automatic_auth_allowed
    return ($allowed -is [bool] -and $allowed)
}

function Test-CurrentAutomaticRecovery {
    param([string]$RecoveryId, $ExpectedStage)
    try {
        $fresh = Invoke-RecoveryRequest
        if ($null -ne $ExpectedStage) {
            $stage = Get-Pc1RecoveryStage $fresh.auth_recovery
            if ($null -eq $stage -or $stage.scope -cne $ExpectedStage.scope -or
                $stage.challenge_id -cne $ExpectedStage.challenge_id -or
                $stage.target_url -cne $ExpectedStage.target_url -or
                $fresh.auth_recovery.active.status -cne 'pc1_claimed') { return $false }
        }
        return ((Test-Pc1AutomaticAuthAllowed $fresh.auth_recovery) -and
            $fresh.auth_recovery.active.recovery_id -ceq $RecoveryId -and
            $fresh.auth_recovery.active.status -in @('requested', 'pc1_claimed') -and
            -not $fresh.auth_recovery.active.manual_request_id)
    } catch { return $false }
}

$repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).ProviderPath
$pythonResolver = Join-Path $PSScriptRoot "resolve-pc1-auth-python.ps1"
if (-not (Test-Path -LiteralPath $pythonResolver -PathType Leaf)) {
    throw "Missing PC1 auth Python resolver."
}
. $pythonResolver
$Python = Resolve-Pc1AuthPython -Requested $Python
. (Join-Path $PSScriptRoot "pc1-auth-recovery-policy.ps1")
. (Join-Path $PSScriptRoot "start-taobao-cdp-browser\http-and-pages.ps1")
. (Join-Path $PSScriptRoot "start-taobao-cdp-browser\browser-processes.ps1")
$startBrowserScript = Join-Path $repoRoot "scripts\start-taobao-cdp-browser.ps1"
$completeAuthScript = Join-Path $repoRoot "scripts\complete-pc1-inplace-auth.ps1"
foreach ($required in @($startBrowserScript, $completeAuthScript)) {
    if (-not (Test-Path -LiteralPath $required)) {
        throw "Missing PC1 auth recovery helper: $required"
    }
}

if (-not $OutputPath) {
    $OutputPath = if ((Get-CrowEnvironmentValue -Name 'CROW_COOKIE_SNAPSHOT' -PathValue)) { (Get-CrowEnvironmentValue -Name 'CROW_COOKIE_SNAPSHOT' -PathValue) } else { Join-Path $DataRoot "secrets\nodes\pc2\taobao-cookies.json" }
}
if (-not $TokenPath) {
    $TokenPath = if ((Get-CrowEnvironmentValue -Name 'CROW_NAS_AUTH_RECOVERY_TOKEN_FILE' -PathValue)) {
        (Get-CrowEnvironmentValue -Name 'CROW_NAS_AUTH_RECOVERY_TOKEN_FILE' -PathValue)
    } else {
        Join-Path $DataRoot "secrets\nas-auth-recovery.token"
    }
}
if (-not $ProfileDir) {
    $ProfileDir = if ((Get-CrowEnvironmentValue -Name 'CROW_AUTH_BROWSER_PROFILE_DIR' -PathValue)) { (Get-CrowEnvironmentValue -Name 'CROW_AUTH_BROWSER_PROFILE_DIR' -PathValue) } else { Join-Path $DataRoot "chrome-cdp-profile-pc1-human-clean" }
}
if (-not $BrowserPath) {
    $BrowserPath = if ((Get-CrowEnvironmentValue -Name 'CROW_AUTH_BROWSER_PATH' -PathValue)) { (Get-CrowEnvironmentValue -Name 'CROW_AUTH_BROWSER_PATH' -PathValue) } else { "C:\Program Files\Google\Chrome\Application\chrome.exe" }
}

Write-WatcherReceipt "checking_control"
try { $response = Invoke-RecoveryRequest }
catch { Write-WatcherReceipt "control_unavailable"; throw }
if (-not (Test-Pc1AutomaticAuthAllowed $response.auth_recovery)) {
    # Missing, stale, or unknown worker evidence never opens or focuses a page.
    Write-WatcherReceipt "automatic_auth_not_allowed"
    exit 0
}
$active = $response.auth_recovery.active
if ($null -eq $active) {
    Write-WatcherReceipt "idle"
    exit 0
}
if ($active.manual_request_id) {
    # The desktop owns this explicit handoff; do not probe or publish concurrently.
    Write-WatcherReceipt "desktop_owned"
    exit 0
}

$recoveryId = [string]$active.recovery_id
$status = [string]$active.status
if (-not $recoveryId -or $status -notin @("requested", "pc1_claimed")) {
    Write-WatcherReceipt "no_pc1_work"
    exit 0
}
try { $stage = Get-Pc1RecoveryStage $response.auth_recovery }
catch { Write-WatcherReceipt "stage_not_ready"; exit 0 }
# Idle and desktop-owned polls do not need to touch the recovery-state file.
$statePath = Join-Path $DataRoot "runtime\pc1-nas-auth-recovery-state.json"
$state = Read-State -Path $statePath
if ($status -eq "requested") {
    $claim = Invoke-RecoveryRequest -Action claim `
        -Body @{ recovery_id = $recoveryId; role = "pc1"; node_id = "pc1" }
    if (-not $claim.ok) {
        Write-WatcherReceipt "claim_rejected"
        exit 1
    }
}

$now = [DateTimeOffset]::UtcNow
$sameRecovery = $null -ne $state -and [string]$state.recovery_id -eq $recoveryId
$targetLookupFailed = $false
$recoveryUrl = if ($null -ne $stage) {
    $stage.target_url
} elseif ($sameRecovery -and $state.target_url -and -not $state.target_lookup_failed) {
    [string]$state.target_url
} elseif ($active.target_url) {
    [string]$active.target_url
} else {
    try {
        $apiStatus = Invoke-RecoveryRequest -Action public_status
        Get-Pc1RecoveryTargetUrl -SolverStatus $apiStatus.captcha_solver -FallbackUrl $StartUrl
    }
    catch {
        $targetLookupFailed = $true
        Write-Warning "NAS target lookup is unavailable; showing the auth entry point and retrying later."
        $StartUrl
    }
}
$openedAt = if ($sameRecovery -and $state.auth_window_opened_at) {
    try { [DateTimeOffset]::Parse([string]$state.auth_window_opened_at) } catch { $null }
} else {
    $null
}
$withinWindow = $null -ne $openedAt -and ($now - $openedAt).TotalSeconds -lt [Math]::Max($LoginWindowSeconds, 1)
$cdpEndpoint = "http://127.0.0.1:$Port"
$tabs = @(Get-CdpTabs -Endpoint $cdpEndpoint)
$preferredId = if ($sameRecovery) { [string]$state.target_id } else { "" }
$authTab = Get-Pc1RecoveryTab -Tabs $tabs -PreferredId $preferredId -TargetUrl $recoveryUrl

# Launching the browser also brings it to the foreground. A closed tab or
# transient tab-list failure is not permission to re-prompt on the same job.
if ($null -eq $authTab -and $sameRecovery -and $state.prompted_at) {
    Write-WatcherReceipt "waiting_for_auth_tab"
    exit 0
}
if ($null -eq $authTab -and -not $withinWindow) {
    if (-not (Test-CurrentAutomaticRecovery -RecoveryId $recoveryId -ExpectedStage $stage)) { exit 0 }
    $browserArgs = @(
        "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass",
        "-File", $startBrowserScript,
        "-Port", $Port,
        "-DataRoot", $DataRoot,
        "-ProfileDir", $ProfileDir,
        "-BrowserPath", $BrowserPath,
        "-DebuggingAddress", "127.0.0.1",
        "-StartUrl", $recoveryUrl,
        "-HumanAuthMode"
    )
    if ($UseSystemProxy) {
        $browserArgs += "-UseSystemProxy"
    }
    & powershell.exe @browserArgs | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "PC1 authentication browser failed to start."
    }
    $openedAt = [DateTimeOffset]::UtcNow
    $authTab = Wait-Pc1RecoveryTab -Endpoint $cdpEndpoint -TargetUrl $recoveryUrl
}
elseif ($null -eq $openedAt) {
    $openedAt = $now
}

$newState = [ordered]@{
    mode = "pc1_nas_auth_recovery"
    recovery_id = $recoveryId
    status = "waiting_for_reusable_auth"
    auth_window_opened_at = $openedAt.ToString("o")
    login_window_seconds = [Math]::Max($LoginWindowSeconds, 1)
    cdp_endpoint = $cdpEndpoint
    output_path = $OutputPath
    target_url = $recoveryUrl
    target_lookup_failed = $targetLookupFailed
    target_id = [string]$authTab.id
    prompted_at = if ($sameRecovery) { [string]$state.prompted_at } else { "" }
    seed_target_url = if ($sameRecovery) { [string]$state.seed_target_url } else { "" }
    seed_target_id = if ($sameRecovery) { [string]$state.seed_target_id } else { "" }
    seed_prompted_at = if ($sameRecovery) { [string]$state.seed_prompted_at } else { "" }
}
$presentedThisPoll = $false
if ($null -ne $authTab -and (Test-Pc1RecoveryPromptDue -SameRecovery $sameRecovery `
        -PromptedAt $newState.prompted_at)) {
    if (-not (Test-CurrentAutomaticRecovery -RecoveryId $recoveryId -ExpectedStage $stage)) { exit 0 }
    # Persist the attempt before presentation; desktop failures must not cause repeat focus.
    $newState["prompted_at"] = [DateTimeOffset]::UtcNow.ToString("o")
    Write-State -Path $statePath -State $newState
    $presentedThisPoll = $true
    $newState["presentation"] = Show-Pc1RecoveryPrompt -Endpoint $cdpEndpoint -TargetId $authTab.id -Port $Port -ProfileDir $ProfileDir
}
Write-State -Path $statePath -State $newState
if ($null -eq $authTab) {
    Write-WatcherReceipt "waiting_for_auth_tab"
    Write-Output "PC1 recovery is waiting for the dedicated authentication tab; no snapshot was published."
    exit 0
}

Write-WatcherReceipt "verifying"
if ($null -ne $stage) {
    $probe = Invoke-Pc1StageProbe -Stage $stage -Python $Python -Endpoint $cdpEndpoint `
        -OutputPath $OutputPath -TargetId $authTab.id -RecoveryId $recoveryId
    $probeOutput = $probe.lines
    $probeExit = $probe.code
    if ($probe.invalid) {
        Write-WatcherReceipt "invalid_result" -ProbeOnly
        Write-WatcherReceipt "verification_pending"
        exit 1
    }
} else {
    $probeOutput = @(& powershell.exe `
        -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File $completeAuthScript `
        -Port $Port -DataRoot $DataRoot -OutputPath $OutputPath -Python $Python `
        -TargetId $authTab.id -NoThrowOnPending)
    $probeExit = $LASTEXITCODE
}
$probeOutcome = if ($probeExit -eq 0) { "probe_exit_zero" } else { Get-WatcherProbeFailure -Lines $probeOutput }
Write-WatcherReceipt $probeOutcome -ProbeOnly
$newState["last_probe_at"] = [DateTimeOffset]::UtcNow.ToString("o")
$newState["last_probe_exit_code"] = $probeExit
Write-State -Path $statePath -State $newState
if ($probeExit -ne 0) {
    $outcome = "verification_pending"
    if ($probeOutcome -eq 'waiting_for_seed_auth') {
        $outcome = "waiting_for_seed_auth"
        if ($null -ne $stage) { Write-WatcherReceipt $outcome; exit 0 }
        try {
            if (-not (Test-CurrentAutomaticRecovery -RecoveryId $recoveryId)) { exit 0 }
            $apiStatus = Invoke-RecoveryRequest -Action public_status
            Show-Pc1RecoverySeedPrompt -State $newState -StatePath $statePath -Endpoint $cdpEndpoint `
                -SolverStatus $apiStatus.captcha_solver -FallbackUrl $StartUrl -Port $Port -ProfileDir $ProfileDir `
                -DeferPresentation:$presentedThisPoll
        }
        catch { Write-Warning 'The required list authentication page is not available yet; recovery remains pending.' }
    }
    Write-WatcherReceipt $outcome
    Write-Output "PC1 verification remains pending (probe exit $probeExit); no snapshot was published."
    exit 0
}

if ($null -ne $stage -and $probe.changed) {
    Write-WatcherReceipt "stage_changed"
    exit 0
}
Write-WatcherReceipt "publishing"
if ($null -ne $stage) {
    $metadata = $probe.metadata
} else {
    $snapshotPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputPath)
    $metadata = Get-Pc1SnapshotMetadata -Path $snapshotPath
}
$ready = Invoke-RecoveryRequest -Action snapshot_ready `
    -Body @{
        recovery_id = $recoveryId
        sha256 = $metadata.digest
        cookie_count = $metadata.count
        created_at_epoch = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    }
if (-not $ready.ok) {
    Write-WatcherReceipt "publication_rejected"
    exit 1
}
Write-WatcherReceipt "snapshot_published"
$newState["status"] = "snapshot_published"
$newState["cookie_count"] = $metadata.count
$newState["snapshot_sha256"] = $metadata.digest
Write-State -Path $statePath -State $newState
Write-Output "Published validated PC1 authentication metadata for recovery $recoveryId without cookie values."
