import { useCallback, useEffect, useState } from "react";
import type { ReactElement, ReactNode } from "react";

// M2 (user directive 2026-12-08): the Models page is a visual model and
// backend browser — hand-rolled SVG marks, per-entity info chips, and each
// approval-gated workflow living INSIDE its entity card. The Qwen-branded
// standalone deployment area is gone; the Basalt backend card owns
// compatibility + install and the native model card owns download + launch,
// because the approval gates are binding product safety, not decoration.
// Every gate, confirm payload, and honest copy survived the move verbatim.
// Hand-rolled SVG keeps the desktop dependency set unchanged (M1 contract
// pattern); the per-file api helper follows the established workspace-file
// pattern (ConfigurationsWorkspace, SettingsWorkspace, ...).
// M3 (user directive 2026-12-08): the Models tab is machine-first —
// "show all of my installed models in different locations... the browser to
// just be a list of models my hardware i can load from huggingface... see
// when a model is running and be able to start and stop it." The tab is now
// three sections — Running (Evo-managed runtimes with Stop + read-only
// probes of foreign model servers), Installed (read-only scan of known
// locations + runtime-profile records), Browse HuggingFace (public catalog
// proxy + weight-only fit estimates + honest link-out) — with the two M2
// acquisition chains folded into one collapsed disclosure. The ownership
// split is binding: Evo starts models under its own management and keeps
// full start/stop control; servers Evo did not start are visible but
// untouchable. Every gate and confirm payload survived verbatim.

const API = (import.meta.env.VITE_EVO_API_BASE || "http://127.0.0.1:8765/api/v1").replace(/\/$/, "");
function formatApiErrorDetail(value: unknown): string {
  if (typeof value === "string") return value;
  if (value == null) return "";
  if (Array.isArray(value)) return value.map(formatApiErrorDetail).filter(Boolean).join(" · ");
  if (typeof value === "object") {
    const record = value as Record<string, unknown>;
    for (const key of ["message", "error", "reason", "detail", "description"]) {
      const candidate = record[key];
      if (typeof candidate === "string" && candidate.trim()) return candidate;
    }
    try { return JSON.stringify(value); } catch { return "Unrecognized error details"; }
  }
  return String(value);
}
async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers ?? {});
  headers.set("X-Evo-Request", "1");
  const response = await fetch(API + path, { ...init, headers });
  if (!response.ok) {
    let detail = response.statusText || "Request failed";
    try {
      const body = await response.json();
      detail = formatApiErrorDetail(body?.detail) || formatApiErrorDetail(body?.message) || formatApiErrorDetail(body?.error) || detail;
    } catch { /* response was not JSON */ }
    throw new Error(`Evo API error (${response.status}): ${detail}`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
const json = (value: unknown): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value),
});
const bytesLabel=(value:number|null|undefined)=>value==null?"Unknown":value>=1024**3?(value/1024**3).toFixed(2)+" GiB":(value/1024**2).toFixed(0)+" MiB";
type DiscoveryRepo = {repository:string;revision:string|null;license:string|null;last_modified:string|null;private:boolean;status?:string;error?:string;artifacts:Array<{path:string;size_bytes:number|null;lfs_size_bytes:number|null}>};
type QuantizationSet = {repository:string;quantization:string;total_size_bytes:number;disk_assessment:string;set_completeness:string;shard_count:number;shard_paths:string[]};
type AuxiliaryArtifact = {repository:string;revision:string;path:string;size_bytes:number;role:string;disk_assessment?:string};
type LocalBackendCandidate = {path:string;sha256:string|null;hash_status?:string;size_bytes:number;configured_candidate?:string};
export type DiscoveryReport = {
  generated_at:string;
  destination:{requested_path:string;free_bytes:number|null;status:string};
  hardware:{gpu_name:string|null;gpu_memory_total_mib:number|null;ram_available_bytes:number|null};
  repositories:DiscoveryRepo[];
  quantization_sets:QuantizationSet[];
  auxiliary_gguf_artifacts:AuxiliaryArtifact[];
  backends:LocalBackendCandidate[];
};

type ModelAcquisitionJob = {
  id:string; status:string; manifest_sha256:string; destination:string; progress_bytes:number; total_bytes:number; current_artifact:string|null; cancel_requested:boolean;
  manifest:{repository:string;revision:string;quantization:string;total_size_bytes:number;artifact_count:number;artifacts:Array<{path:string;size_bytes:number;sha256:string}>};
  result?:{destination?:string;artifact_count?:number;total_size_bytes?:number}|null;
  error?:string|null;
};
// F3: stage-honesty labeling for acquisition. Only the states the job API
// actually reports are mapped (previewed / acquiring / completed / failed /
// cancelled / interrupted); downstream configure-activate-validate are NOT
// part of this workflow and are stated as such rather than implied.
type AcqStageState = "done" | "active" | "pending" | "failed" | "cancelled" | "interrupted";
function acquisitionStages(job:ModelAcquisitionJob):Array<{id:string;label:string;hint:string;state:AcqStageState}>{
  const s=job.status;
  const approved=s!=="previewed";
  const download:AcqStageState=s==="acquiring"?"active":s==="completed"?"done":s==="failed"?"failed":s==="cancelled"?"cancelled":s==="interrupted"?"interrupted":"pending";
  return [
    {id:"preview",label:"Preview",hint:"Pinned manifest stored; nothing downloaded and the destination is not created",state:"done"},
    {id:"approve",label:"Approval",hint:approved?"You authorized this exact manifest and destination":"You authorize the exact manifest and destination",state:approved?"done":"active"},
    {id:"download",label:"Download & verify",hint:"Transfer runs; each artifact is SHA-256 verified",state:download},
    {id:"verified",label:"Verified at destination",hint:"Files verified on disk; activation is a separate workflow",state:s==="completed"?"done":"pending"},
  ];
}
function AcquisitionStageTrack({job}:{job:ModelAcquisitionJob}){
  const stages=acquisitionStages(job);
  const nodes:Array<ReactElement>=[];
  stages.forEach((stage,i)=>{
    if(i>0)nodes.push(<span className="acq-connector" key={"c"+i} aria-hidden="true">→</span>);
    nodes.push(<span className={"acq-stage "+stage.state} key={stage.id} title={stage.hint}>
      <span className="acq-stage-dot" aria-hidden="true">{stage.state==="done"?"✓":stage.state==="active"?"●":"○"}</span>
      <strong>{stage.label}</strong>
    </span>);
  });
  return <div className="acq-stages">
    <div className="acq-stage-track" aria-label="Acquisition workflow stages">{nodes}</div>
    <p className="policy-note">API workflow status: <code>{job.status}</code>. Configuring a model, activating a runtime, and validating it are separate workflows — acquisition verifies files at the destination and stops; it never activates or launches the model.</p>
  </div>;
}

type BackendReleaseCatalog = {catalog:Array<{repository:string;status:string;releases:Array<{tag:string;name:string;release_url:string;published_at:string|null;assets:Array<{name:string;size_bytes:number|null;digest:string|null;download_url:string|null}>}>}>};
export type InstalledBackend = {id:string;status:string;manifest:{repository:string;tag:string;asset_name:string;integrity_mode:string};manifest_sha256:string;result:{executable_path:string;archive_sha256:string;publisher_digest:string|null;runtime_activated:boolean}|null;updated_at:string};
type BackendInstallJob = {id:string;status:string;manifest_sha256:string;manifest:{repository:string;tag:string;asset_name:string;size_bytes:number;publisher_digest:string|null;integrity_mode:string;destination:string;destination_root:string};result?:{executable_path?:string;archive_sha256?:string;integrity_mode?:string;runtime_activated?:boolean}|null;error?:string|null;progress_bytes:number;total_bytes:number;current_stage:string;cancel_requested:boolean};

type BasaltHostPreflight = {eligible:boolean;evidence:Record<string,any>;reasons:string[]};
type BasaltPreflight = {backend:string;backend_version:string;model:string;model_revision:string;host:BasaltHostPreflight};
type BasaltInstallState = {id:string;status:string;stage:string;manifest_sha256:string;manifest?:{version:string;size_bytes:number;sha256:string;destination_root:string};result?:{destination:string;binary:string;expert_profile:string;venv_python:string}|null;error?:string|null;progress_bytes?:number};
type BasaltModelState = {id:string;status:string;manifest_sha256:string;destination:string;manifest:{repository:string;revision:string;quantization:string;total_size_bytes:number;artifacts:Array<{path:string;sha256:string;size_bytes:number}>};result?:{destination:string}|null;error?:string|null;progress_bytes:number;total_bytes:number};
type BasaltDeploymentPreview = {status:string;proposal_id:string;fingerprint:string;expires_at:string;model:string;model_sha256:string;backend:string;configuration:Record<string,any>;host:Record<string,any>;resource_gate:Record<string,any>};
type BasaltLaunchResult = {status:string;model_id?:string;base_url?:string;active_in_chat?:boolean;evidence?:Record<string,any>;runtime?:{id:string};};
type MarkKind = "qwen" | "basalt" | "engine" | "disk" | "gguf" | "weights";
function BrowserMark({kind}:{kind:MarkKind}) {
  // Hand-rolled stroke glyphs on a violet-gradient tile: qwen = ringed core
  // with an orbiting satellite (mixture-of-experts motif), basalt = faceted
  // hex stone, engine = bolt in a circle (inference engine), disk = storage
  // cylinder, gguf = slab stack (sharded quantized weights), weights =
  // cube with fold edges (safetensors repository). No icon library; the
  // dependency set stays pinned.
  const glyphs:Record<MarkKind,ReactElement> = {
    qwen: <><circle cx="12" cy="12" r="7" /><circle cx="12" cy="12" r="2.4" fill="currentColor" stroke="none" /><circle cx="18.4" cy="6.4" r="1.6" fill="currentColor" stroke="none" /></>,
    basalt: <><path d="M12 3l7 4.5v9L12 21l-7-4.5v-9L12 3z" /><path d="M12 8l3.5 2.2v4L12 16.5 8.5 14.2v-4L12 8z" opacity=".55" /></>,
    engine: <><circle cx="12" cy="12" r="7.5" /><path d="M12.9 7.2L9.4 13h2.7l-.9 4.3L14.6 11h-2.6l.9-3.8z" fill="currentColor" stroke="none" /></>,
    disk: <><ellipse cx="12" cy="7" rx="7" ry="3" /><path d="M5 7v10c0 1.7 3.1 3 7 3s7-1.3 7-3V7" /><path d="M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3" opacity=".55" /></>,
    gguf: <><rect x="4" y="4.5" width="16" height="4.2" rx="1.2" /><rect x="4" y="9.9" width="16" height="4.2" rx="1.2" opacity=".7" /><rect x="4" y="15.3" width="16" height="4.2" rx="1.2" opacity=".45" /></>,
    weights: <><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z" /><path d="M4 7.5l8 4.5 8-4.5M12 12v9" opacity=".55" /></>,
  };
  return <span className={"browser-mark mark-"+kind} aria-hidden="true">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">{glyphs[kind]}</svg>
  </span>;
}

function InfoChip({children}:{children:ReactNode}) {
  return <span className="browser-chip">{children}</span>;
}
function StatusChip({tone,children}:{tone:"done"|"active"|"idle"|"bad";children:ReactNode}) {
  return <span className={"browser-status status-"+tone}>{children}</span>;
}
function ChainSteps({steps}:{steps:Array<{label:string;state:"done"|"active"|"todo";hint?:string}>}) {
  return <div className="chain-steps" role="list" aria-label="Workflow stages">
    {steps.map(s=><span role="listitem" key={s.label} className={"chain-step "+s.state} title={s.hint}>
      <span className="chain-step-dot" aria-hidden="true">{s.state==="done"?"✓":s.state==="active"?"●":"○"}</span>
      <strong>{s.label}</strong>
    </span>)}
  </div>;
}
// The Basalt chain is one approval sequence shared by two cards: the
// backend card renders compatibility + install, the native model card
// renders download + launch. State lives here so both cards agree.
export function useBasaltFlow() {
  const [preflight,setPreflight]=useState<BasaltPreflight|null>(null);
  const [host,setHost]=useState<BasaltHostPreflight|null>(null);
  const [backendPreview,setBackendPreview]=useState<BasaltInstallState|null>(null);
  const [backendJob,setBackendJob]=useState<BasaltInstallState|null>(null);
  const [modelJob,setModelJob]=useState<BasaltModelState|null>(null);
  const [deployment,setDeployment]=useState<BasaltDeploymentPreview|null>(null);
  const [launch,setLaunch]=useState<BasaltLaunchResult|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");

  async function refreshHost() {
    const value=await api<BasaltPreflight>("/hardware/basalt/preflight");
    setPreflight(value);setHost(value.host);
  }
  async function refreshInstalledArtifacts() {
    const [backends,models]=await Promise.all([
      api<{items:BasaltInstallState[]}>("/hardware/basalt/installations"),
      api<{items:BasaltModelState[]}>("/hardware/basalt/model-acquisitions"),
    ]);
    const installedBackend=backends.items.find(item=>item.status==="completed")
      ||backends.items.find(item=>item.status==="installing")||null;
    const acquiredModel=models.items.find(item=>item.status==="completed")
      ||models.items.find(item=>item.status==="acquiring")||null;
    setBackendJob(installedBackend);
    setModelJob(acquiredModel);
    if(installedBackend?.status==="completed"&&acquiredModel?.status==="completed") {
      setNotice("Evo found your existing Basalt installation and SHA-verified Qwen4 model. You can prepare a fresh deployment preview.");
    } else if(installedBackend?.status==="completed") {
      setNotice("Evo found your existing Basalt 0.7.0 installation.");
    }
  }
  useEffect(()=>{
    void refreshHost().catch(e=>setError(e instanceof Error?e.message:String(e)));
    void refreshInstalledArtifacts().catch(e=>setError(e instanceof Error?e.message:String(e)));
  },[]);
  useEffect(()=>{
    if(!backendJob||!["installing"].includes(backendJob.status))return;
    const timer=window.setInterval(()=>void api<BasaltInstallState>("/hardware/backend-installations/basalt/"+encodeURIComponent(backendJob.id)).then(setBackendJob).catch(e=>setError(e instanceof Error?e.message:String(e))),1500);
    return()=>window.clearInterval(timer);
  },[backendJob?.id,backendJob?.status]);
  useEffect(()=>{
    if(!modelJob||modelJob.status!=="acquiring")return;
    const timer=window.setInterval(()=>void api<BasaltModelState>("/hardware/model-acquisitions/basalt/"+encodeURIComponent(modelJob.id)).then(setModelJob).catch(e=>setError(e instanceof Error?e.message:String(e))),1500);
    return()=>window.clearInterval(timer);
  },[modelJob?.id,modelJob?.status]);
  async function prepareBackend() {
    setBusy(true);setError("");setNotice("");
    try {
      const value=await api<BasaltInstallState>("/hardware/backend-installations/basalt/preview",json({}));
      setBackendPreview(value);setNotice("Basalt 0.7.0 is ready for review. Nothing has been downloaded.");
    } catch(e){setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function installBackend() {
    if(!backendPreview)return;
    const m=backendPreview.manifest;
    if(!m||!window.confirm("Install the pinned Basalt 0.7.0 Linux x64 backend?\n\nArchive: "+bytesLabel(m.size_bytes)+"\nSHA-256: "+m.sha256+"\nDestination: "+m.destination_root+"\n\nThis creates an isolated Python environment and does not launch a model."))return;
    setBusy(true);setError("");
    try {
      const result=await api<BasaltInstallState>("/hardware/backend-installations/basalt/"+encodeURIComponent(backendPreview.id)+"/approve",json({approved:true,manifest_sha256:backendPreview.manifest_sha256}));
      setBackendJob({...backendPreview,...result,status:"installing"});
      setNotice("Basalt installation started. Evo is verifying the archive and building its isolated Python environment.");
    } catch(e){setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function prepareModel() {
    setBusy(true);setError("");setNotice("");
    try {
      const result=await api<BasaltModelState>("/hardware/model-acquisitions/basalt/preview",json({}));
      setModelJob(result);
      setNotice("The exact Qwen4 NVFP4 pack is pinned and verified. No model bytes have been downloaded.");
    } catch(e){setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function downloadModel() {
    if(!modelJob)return;
    const file=modelJob.manifest.artifacts[0];
    if(!window.confirm("Download the official Qwen4-35B-A3B Basalt pack?\n\nSize: "+bytesLabel(file.size_bytes)+"\nSHA-256: "+file.sha256+"\nRevision: "+modelJob.manifest.revision+"\nDestination: "+modelJob.destination+"\n\nThis is a native .basalt pack, not GGUF."))return;
    setBusy(true);setError("");
    try {
      const result=await api<BasaltModelState>("/hardware/model-acquisitions/basalt/"+encodeURIComponent(modelJob.id)+"/approve",json({approved:true,manifest_sha256:modelJob.manifest_sha256}));
      setModelJob({...modelJob,...result,status:"acquiring"});
      setNotice("Qwen4 download started. Evo will verify the complete file against its pinned SHA-256.");
    } catch(e){setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function prepareDeployment() {
    if(!modelJob||!backendJob)return;
    setBusy(true);setError("");setNotice("");
    try {
      const result=await api<BasaltDeploymentPreview>(
        "/hardware/basalt/deployment/preview?model_acquisition_job_id="+encodeURIComponent(modelJob.id)+"&backend_install_job_id="+encodeURIComponent(backendJob.id),
        {method:"POST"}
      );
      setDeployment(result);
      setNotice("Evo verified the model, backend, expert profile, and current resource gate. Review the launch configuration.");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function launchModel() {
    if(!deployment)return;
    if(!window.confirm("Launch Qwen4 under Evo's managed runtime and activate it for Evo chat?\n\nBackend: "+deployment.backend+"\nModel SHA-256: "+deployment.model_sha256+"\nContext: 8192 · one request · int8 KV · SSD-backed PLE\n\nEvo will require a real response, a long-prompt tail test, and attributable GPU memory before activation. Existing inference services will not be stopped."))return;
    setBusy(true);setError("");setNotice("Evo is starting Qwen4 and will not activate it unless every verification passes.");
    try {
      const result=await api<BasaltLaunchResult>("/hardware/basalt/deployment/"+encodeURIComponent(deployment.proposal_id)+"/launch",json({approved:true,fingerprint:deployment.fingerprint}));
      setLaunch(result);
      if(result.active_in_chat)setNotice("Qwen4 passed inference, long-prompt, process-identity, and GPU checks. It is now active in Evo chat.");
      else setError("Qwen4 did not reach verified activation.");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }

  return {preflight,host,backendPreview,backendJob,modelJob,deployment,launch,busy,error,notice,
    refreshHost,refreshInstalledArtifacts,prepareBackend,installBackend,prepareModel,downloadModel,prepareDeployment,launchModel};
}
export type BasaltFlow = ReturnType<typeof useBasaltFlow>;
const fmt=(v:any)=>v==null?"Unknown":String(v);

function CardHead({kind,badge,title,sub,chips}:{kind:MarkKind;badge:string;title:string;sub:string;chips:ReactNode}) {
  return <div className="browser-card-head">
    <BrowserMark kind={kind}/>
    <div className="browser-card-title">
      <span className="browser-badge">{badge}</span>
      <h3>{title}</h3>
      <p>{sub}</p>
    </div>
    <div className="browser-card-chips">{chips}</div>
  </div>;
}

type BasaltBackendCardProps = {flow:BasaltFlow};
function BasaltBackendCard({flow}:BasaltBackendCardProps) {
  const [open,setOpen]=useState(false);
  // Destructured so the approval-gate JSX stays byte-identical to the pins.
  const {preflight,host,backendPreview,backendJob,busy,error,notice,refreshHost,prepareBackend,installBackend}=flow;
  const version=preflight?.backend_version||"0.7.0";
  const installed=backendJob?.status==="completed";
  return <article className="browser-card" data-backend="basalt">
    <CardHead kind="basalt" badge="NATIVE RUNTIME" title={"Basalt "+version}
      sub="Native inference backend for the Qwen4 .basalt model pack. Isolated environment, SHA-verified archive, never auto-activated."
      chips={<>
        <InfoChip>Linux x86-64</InfoChip>
        <StatusChip tone={installed?"done":backendJob?.status==="installing"?"active":"idle"}>{installed?"Installed":backendJob?.status==="installing"?"Installing":"Not installed"}</StatusChip>
        <StatusChip tone={host?(host.eligible?"done":"bad"):"idle"}>{host?(host.eligible?"Host gate open":"Host gate closed"):"Checking host…"}</StatusChip>
      </>} />
    <div className="browser-card-actions">
      <button type="button" className="quiet-button" onClick={()=>setOpen(!open)}>{open?"Close":"Compatibility & install"}</button>
    </div>
    {open&&<div className="browser-card-detail">
      <ChainSteps steps={[
        {label:"Compatibility",state:host?(host.eligible?"done":"active"):"active",hint:"Host gate: GPU, VRAM, RAM, and platform evidence from the live probe"},
        {label:"Install backend",state:installed?"done":backendJob?.status==="installing"?"active":"todo",hint:"Preview stores a pinned manifest; approval downloads and verifies it"},
      ]} />
      <div className="browser-detail-heading"><strong>1 · Hardware compatibility</strong><button type="button" className="quiet-button" disabled={busy} onClick={()=>void refreshHost().catch(e=>console.error(e))}>Refresh check</button></div>
      {host?<><div className="browser-evidence">
        <InfoChip>GPU: {fmt(host.evidence.gpu)}</InfoChip>
        <InfoChip>Compute: {fmt(host.evidence.compute_capability)}</InfoChip>
        <InfoChip>VRAM: {fmt(host.evidence.vram_total_mib)} MiB</InfoChip>
        <InfoChip>Available RAM: {fmt(host.evidence.ram_available_mib)} MiB</InfoChip>
        <InfoChip>Driver: {fmt(host.evidence.driver)}</InfoChip>
      </div>
        {host.eligible?<p className="policy-note">Host compatibility gate passed. Runtime resource fit is checked again immediately before launch.</p>:<div className="workspace-error">{host.reasons.join(" · ")}</div>}</>:<p>Checking the host…</p>}
      <div className="browser-detail-heading"><strong>2 · Install the backend</strong><span>{backendJob?.status||"Not installed"}</span></div>
      {backendJob?.status==="completed"?<p className="policy-note">Basalt 0.7.0 is already installed and recognized by Evo. Executable: {backendJob.result?.binary||"verified install record"}</p>:!backendPreview?<button type="button" className="quiet-button" disabled={busy||!host?.eligible||backendJob?.status==="installing"} onClick={()=>void prepareBackend()}>Prepare Basalt 0.7.0 install</button>:<><p>Basalt 0.7.0 · Linux x86-64 · pinned release archive · SHA-256 verified</p><p className="policy-note">{backendPreview.manifest?.destination_root}</p><button type="button" className="primary-button" disabled={busy||backendJob?.status==="installing"||backendJob?.status==="completed"} onClick={()=>void installBackend()}>{busy?"Working…":"Approve and install Basalt"}</button></>}
      {backendJob&&<p className="policy-note">Backend status: {backendJob.status} · {backendJob.stage}{backendJob.error?" · "+backendJob.error:""}</p>}
      {error&&<div className="workspace-error" role="alert">{error}</div>}
      {notice&&<div className="policy-note" role="status">{notice}</div>}
    </div>}
  </article>;
}
type NativeModelCardProps = {flow:BasaltFlow};
function NativeModelCard({flow}:NativeModelCardProps) {
  const [open,setOpen]=useState(false);
  // Destructured so the approval-gate JSX stays byte-identical to the pins.
  const {preflight,host,backendJob,modelJob,deployment,launch,busy,error,notice,
    prepareModel,downloadModel,prepareDeployment,launchModel,refreshInstalledArtifacts}=flow;
  const acquired=modelJob?.status==="completed";
  return <article className="browser-card" data-format="native">
    <CardHead kind="qwen" badge="NATIVE · BASALT PACK" title="Qwen4-35B-A3B"
      sub="Native .basalt model pack served by the Basalt runtime. Pinned revision, SHA-256 verified, approval-gated end to end."
      chips={<>
        <InfoChip>35B params · A3B active</InfoChip>
        {preflight&&<InfoChip>{preflight.model} · {preflight.model_revision?.slice(0,8)}</InfoChip>}
        <StatusChip tone={backendJob?.status==="completed"?"done":"idle"}>{backendJob?.status==="completed"?"Backend installed":"Backend not installed"}</StatusChip>
        <StatusChip tone={acquired?"done":modelJob?.status==="acquiring"?"active":"idle"}>{acquired?"Downloaded":modelJob?.status==="acquiring"?"Downloading":"Not downloaded"}</StatusChip>
      </>} />
    <div className="browser-card-actions">
      <button type="button" className="quiet-button" onClick={()=>setOpen(!open)}>{open?"Close":"Deploy & run"}</button>
      <button type="button" className="quiet-button" disabled={busy} onClick={()=>void refreshInstalledArtifacts().catch(e=>console.error(e))}>Refresh installed files</button>
    </div>
    {open&&<div className="browser-card-detail">
      <ChainSteps steps={[
        {label:"Acquire model",state:acquired?"done":modelJob?.status==="acquiring"?"active":"todo",hint:"Preview pins the manifest; approval downloads and verifies every artifact"},
        {label:"Review & launch",state:launch?"done":deployment?"active":"todo",hint:"Deployment preview plus verified activation into Evo chat"},
      ]} />
      <div className="browser-detail-heading"><strong>1 · Acquire the model</strong><span>{modelJob?.status||"Not downloaded"}</span></div>
      <p className="policy-note">Requires the Basalt backend — its compatibility check and install live on the Backends tab.</p>
      {modelJob?.status==="completed"?<p className="policy-note">Qwen4 is already acquired and SHA-256 verified. Model: {modelJob.result?.destination||modelJob.destination}</p>:!modelJob?<button type="button" className="quiet-button" disabled={busy||!host?.eligible} onClick={()=>void prepareModel()}>Prepare Qwen4 model download</button>:<><p>{modelJob.manifest?.repository} · {modelJob.manifest?.revision} · {bytesLabel(modelJob.manifest?.total_size_bytes)}</p><p className="policy-note">Destination: {modelJob.destination}<br/>SHA-256: {modelJob.manifest?.artifacts?.[0]?.sha256}</p><button type="button" className="primary-button" disabled={busy||!["previewed","failed","interrupted","cancelled"].includes(modelJob.status)} onClick={()=>void downloadModel()}>{modelJob.status==="acquiring"?"Downloading…":"Approve and download Qwen4"}</button></>}
      {modelJob&&<p className="policy-note">Model status: {modelJob.status} · {bytesLabel(modelJob.progress_bytes)} / {bytesLabel(modelJob.total_bytes)}{modelJob.error?" · "+modelJob.error:""}</p>}
      <div className="browser-detail-heading"><strong>2 · Review and launch</strong><span>{deployment?"Ready for approval":"Waiting for verified artifacts"}</span></div>
      <button type="button" className="quiet-button" disabled={busy||backendJob?.status!=="completed"||modelJob?.status!=="completed"} onClick={()=>void prepareDeployment()}>Prepare deployment preview</button>
      {deployment&&<><p className="policy-note">Configuration: 8K context · one request · int8 KV · PLE direct from SSD · dynamic vision · 2 GiB RAM reserve</p><p className="policy-note">Resource gate: {JSON.stringify(deployment.resource_gate)}</p><button type="button" className="primary-button" disabled={busy} onClick={()=>void launchModel()}>Approve launch and test Qwen4</button></>}
      {launch&&<p className="policy-note">Launch result: {launch.status} · {launch.model_id||""} · {launch.base_url||""}</p>}
      {error&&<div className="workspace-error" role="alert">{error}</div>}
      {notice&&<div className="policy-note" role="status">{notice}</div>}
    </div>}
  </article>;
}
type GgufModelCardProps = {discovery:DiscoveryReport|null;discoveryError:string};
function GgufModelCard({discovery,discoveryError}:GgufModelCardProps) {
  const [open,setOpen]=useState(false);
  const [destination,setDestination]=useState("/mnt/evo-ssd/evo/models");
  const [quantization,setQuantization]=useState("Q4_K_M");
  const [job,setJob]=useState<ModelAcquisitionJob|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const sets=discovery?.quantization_sets||[];
  const ggufRepo=discovery?.repositories.find(r=>r.repository.includes("GGUF"));
  const repoTotal=ggufRepo?ggufRepo.artifacts.reduce((sum,a)=>sum+(a.size_bytes??a.lfs_size_bytes??0),0):null;
  const aux=discovery?.auxiliary_gguf_artifacts||[];
  useEffect(()=>{
    if(!job||job.status!=="acquiring")return;
    const id=window.setInterval(()=>{
      void api<ModelAcquisitionJob>("/hardware/model-acquisitions/"+encodeURIComponent(job.id))
        .then(setJob).catch(e=>setError(e instanceof Error?e.message:String(e)));
    },1000);
    return()=>window.clearInterval(id);
  },[job?.id,job?.status]);
  // The old panel offered static quantizations (Q3_K_M, Q5_K_M) that the
  // repository does not actually ship. Options now come from discovery.
  useEffect(()=>{
    if(sets.length&&!sets.some(q=>q.quantization===quantization))setQuantization(sets[0].quantization);
  },[sets,quantization]);
  async function preview() {
    setBusy(true);setError("");setNotice("");setJob(null);
    try {
      const result=await api<ModelAcquisitionJob>("/hardware/model-acquisitions/preview",json({destination,quantization}));
      setJob(result);setNotice("Preview stored. No model files have been downloaded and the destination has not been created.");
    } catch(e){setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function approve() {
    if(!job)return;
    const message=[
      "Approve downloading and verifying the model artifacts?",
      "Repository: "+job.manifest.repository,"Revision: "+job.manifest.revision,
      "Quantization: "+job.manifest.quantization,"Size: "+bytesLabel(job.manifest.total_size_bytes),
      "Destination: "+job.destination,"Manifest SHA-256: "+job.manifest_sha256,
      "This does not activate or launch the model."
    ].join("\n");
    if(!window.confirm(message))return;
    setBusy(true);setError("");setNotice("Acquisition request submitted. The transfer is running; this request may take some time.");
    try {
      const result=await api<ModelAcquisitionJob>("/hardware/model-acquisitions/"+encodeURIComponent(job.id)+"/approve",json({
        approved:true,manifest_sha256:job.manifest_sha256,destination:job.destination
      }));
      setJob(result);setNotice("Acquisition workflow returned status: "+result.status+". Model activation was not performed.");
    } catch(e){setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function cancel() {
    if(!job)return;
    setBusy(true);setError("");
    try {
      const result=await api<ModelAcquisitionJob>("/hardware/model-acquisitions/"+encodeURIComponent(job.id)+"/cancel",json({}));
      setJob(result);setNotice("Cancellation requested. Evo will stop at a safe transfer boundary and retain resumable partial files.");
    } catch(e){setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  return <article className="browser-card" data-format="gguf">
    <CardHead kind="qwen" badge="GGUF · llama.cpp" title="Qwen4-35B-A3B"
      sub="GGUF quantizations for llama.cpp-family runtimes. Discover the shipped sets, preview the exact manifest, then explicitly authorize download."
      chips={<>
        <InfoChip>35B params · A3B active</InfoChip>
        {ggufRepo&&<InfoChip>{ggufRepo.license||"license unknown"} · {ggufRepo.revision?.slice(0,8)}</InfoChip>}
        {repoTotal!=null&&<InfoChip>{bytesLabel(repoTotal)} across all sets</InfoChip>}
        <StatusChip tone={job?.status==="completed"?"done":job?.status==="acquiring"?"active":"idle"}>{job?.status==="completed"?"Downloaded":job?.status==="acquiring"?"Downloading":job?.status==="previewed"?"Previewed":"Not downloaded"}</StatusChip>
      </>} />
    {sets.length>0&&<div className="quant-strip" aria-label="Discovered quantization sets">
      {sets.map(q=><span key={q.quantization} className={"quant-chip fit-"+q.disk_assessment} title={"Set completeness: "+q.set_completeness+" · disk: "+q.disk_assessment}>
        <strong>{q.quantization}</strong>
        <small>{q.shard_count} shards · {bytesLabel(q.total_size_bytes)}</small>
      </span>)}
    </div>}
    {aux.length>0&&<p className="browser-aux-note">Auxiliary artifacts: {aux.map((a,i)=><span key={a.path}>{i>0?" · ":""}{a.path.split("/").pop()} · {a.role.replaceAll("_"," ")} · {bytesLabel(a.size_bytes)}</span>)}</p>}
    <div className="browser-card-actions">
      <button type="button" className="quiet-button" onClick={()=>setOpen(!open)}>{open?"Close":"Get GGUF"}</button>
    </div>
    {open&&<div className="browser-card-detail">
      <ChainSteps steps={[
        {label:"Preview manifest",state:job?"done":"active",hint:"Pins repository, revision, quantization, destination, and per-artifact SHA-256"},
        {label:"Approve & verify",state:job?.status==="completed"?"done":job?.status==="acquiring"?"active":job?"active":"todo",hint:"Download verifies every artifact at the destination; activation is separate"},
      ]} />
      {discoveryError&&<div className="workspace-error" role="alert">{discoveryError}</div>}
      <div className="runtime-details">
        <label>Model destination<input aria-label="Model destination" value={destination} onChange={e=>setDestination(e.target.value)} disabled={busy}/></label>
        <label>Quantization<select aria-label="Model quantization" value={quantization} onChange={e=>setQuantization(e.target.value)} disabled={busy||!sets.length}>
          {!sets.length&&<option>Loading quantizations…</option>}
          {sets.map(q=><option key={q.quantization} value={q.quantization}>{q.quantization} · {q.shard_count} shards · {bytesLabel(q.total_size_bytes)}</option>)}
        </select></label>
      </div>
      {discovery&&<p className="policy-note">Disk fit and sizes were assessed by discovery against {discovery.destination.requested_path}. Set completeness is reported per quantization above.</p>}
      <div className="inline-actions"><button className="quiet-button" disabled={busy||!destination.trim()} onClick={()=>void preview()}>Prepare acquisition preview</button></div>
      {error&&<div className="workspace-error" role="alert">{error}</div>}
      {notice&&<div className="policy-note" role="status">{notice}</div>}
      {job&&<div className="policy-note">
        <AcquisitionStageTrack job={job}/>
        <p>{job.manifest.repository} · {job.manifest.revision} · {job.manifest.quantization}</p>
        <p>{job.manifest.artifact_count} artifacts · {bytesLabel(job.manifest.total_size_bytes)} · destination {job.destination}</p>
        <p>Manifest SHA-256: <code>{job.manifest_sha256}</code></p>
        {job.error&&<div className="workspace-error" role="alert">{job.error}</div>}
        <details className="workflow-details">
          <summary>Review artifact manifest <span>{job.manifest.artifact_count} files · {bytesLabel(job.manifest.total_size_bytes)} · SHA-256 per artifact</span></summary>
          <div className="process-table"><div className="process-row process-header"><span>Artifact</span><span>Size</span><span>SHA-256</span></div>
            {job.manifest.artifacts.map(a=><div className="process-row" key={a.path}><strong>{a.path}</strong><span>{bytesLabel(a.size_bytes)}</span><code>{a.sha256.slice(0,16)}…</code></div>)}
          </div>
        </details>
        {job.status==="acquiring"&&<><p>Progress: {job.total_bytes>0?Math.min(100,job.progress_bytes/job.total_bytes*100).toFixed(1):"0.0"}% · {bytesLabel(job.progress_bytes)} of {bytesLabel(job.total_bytes)}</p><p>Current artifact: {job.current_artifact||"Preparing transfer"}{job.cancel_requested?" · cancellation requested":""}</p><div className="inline-actions"><button className="quiet-button" disabled={busy||job.cancel_requested} onClick={()=>void cancel()}>Cancel download</button></div></>}
        {["previewed","failed","interrupted","cancelled"].includes(job.status)&&<div className="inline-actions"><button className="quiet-button" disabled={busy} onClick={()=>void approve()}>{job.status==="previewed"?"Approve download and verify":"Retry with approval"}</button></div>}
      </div>}
      <p className="policy-note">Transfer progress is recorded per artifact and cooperative cancellation preserves resumable partial files. Acquisition verifies files at the destination and never activates or launches the model.</p>
    </div>}
  </article>;
}
function LlamacppBackendCard() {
  const [open,setOpen]=useState(false);
  const [catalog,setCatalog]=useState<BackendReleaseCatalog|null>(null);
  const [installed,setInstalled]=useState<InstalledBackend[]>([]);
  const [releaseKey,setReleaseKey]=useState("");
  const [assetName,setAssetName]=useState("");
  const [job,setJob]=useState<BackendInstallJob|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [capabilityEvidence,setCapabilityEvidence]=useState<Record<string,{status:string;version_text:string;capabilities:Record<string,boolean>;dependency_status:string;limitations:string[]}>>({});
  const releases=(catalog?.catalog||[]).flatMap(c=>c.releases.map(r=>({...r,repository:c.repository})));
  const selected=releases.find(r=>r.repository+":"+r.tag===releaseKey);
  const assets=selected?.assets.filter(a=>a.download_url&&a.size_bytes&&a.name.toLowerCase().match(/\.(tar\.gz|tar\.xz|tgz|zip)$/))||[];
  const refresh=useCallback(async()=>{
    setBusy(true);setError("");setNotice("");
    try {
      const [result,inventory]=await Promise.all([
        api<BackendReleaseCatalog>("/hardware/backend-releases"),
        api<{items:InstalledBackend[]}>("/hardware/backend-installations")
      ]);
      setCatalog(result);setInstalled(inventory.items);
      const first=(result.catalog||[]).flatMap(c=>c.releases.map(r=>({...r,repository:c.repository})))[0];
      if(first){setReleaseKey(first.repository+":"+first.tag);setAssetName("");}
    } catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  },[]);
  useEffect(()=>{void refresh();},[refresh]);
  useEffect(()=>{
    if(!job||job.status!=="installing")return;
    const id=window.setInterval(()=>{
      void api<BackendInstallJob>("/hardware/backend-installations/"+encodeURIComponent(job.id))
        .then(value=>{setJob(value);if(value.status==="completed")void refresh();})
        .catch(e=>setError(e instanceof Error?e.message:String(e)));
    },1000);
    return()=>window.clearInterval(id);
  },[job?.id,job?.status,refresh]);
  async function preview(){
    if(!selected||!assetName)return;
    setBusy(true);setError("");setNotice("");setJob(null);
    try{
      const result=await api<BackendInstallJob>("/hardware/backend-installations/preview",json({
        repository:selected.repository,tag:selected.tag,asset_name:assetName
      }));
      setJob(result);setNotice("Backend preview stored. No release asset has been downloaded.");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function cancel(){
    if(!job||job.status!=="installing"||job.cancel_requested)return;
    if(!window.confirm("Request cancellation of this backend download/install? The worker will stop at the next safe boundary."))return;
    setBusy(true);setError("");
    try{
      const result=await api<BackendInstallJob>("/hardware/backend-installations/"+encodeURIComponent(job.id)+"/cancel",{method:"POST"});
      setJob(result);setNotice("Backend installation cancellation requested.");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function approve(){
    if(!job)return;
    const m=job.manifest;
    const message=[
      "Approve backend download and side-by-side installation?",
      "Release: "+m.repository+" @ "+m.tag,
      "Asset: "+m.asset_name,"Size: "+bytesLabel(m.size_bytes),
      "Integrity: "+m.integrity_mode,"Install path: "+m.destination,
      "No existing backend will be overwritten. The binary will not be executed and no runtime profile will be changed."
    ].join("\n");
    if(!window.confirm(message))return;
    setBusy(true);setError("");setNotice("Backend installation request submitted.");
    try{
      const result=await api<BackendInstallJob>("/hardware/backend-installations/"+encodeURIComponent(job.id)+"/approve",json({
        approved:true,manifest_sha256:job.manifest_sha256
      }));
      setJob(result);setNotice("Backend installation status: "+result.status+". It has not been activated.");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function probeBackend(item:InstalledBackend){
    if(!window.confirm("Approve executing this exact integrity-verified backend installation with --version and --help?\\n\\n"+item.manifest.repository+" @ "+item.manifest.tag+"\\n"+(item.result?.executable_path||"Executable path unavailable")+"\\n\\nEvo will record the observed flags and whether the dynamic loader resolves dependencies for these invocations. This is not a model compatibility test."))return;
    setBusy(true);setError("");setNotice("");
    try{
      const result=await api<{status:string;version_text:string;capabilities:Record<string,boolean>;dependency_status:string;limitations:string[]}>(
        "/hardware/backend-installations/"+encodeURIComponent(item.id)+"/capability-probe",
        json({approved:true})
      );
      setCapabilityEvidence(current=>({...current,[item.id]:result}));
      setNotice("Backend capability probe recorded. This does not prove Qwen4 compatibility or CUDA execution.");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  const allAssets=releases.flatMap(r=>r.assets);
  const withDigest=allAssets.filter(a=>a.digest).length;
  return <article className="browser-card" data-backend="llamacpp">
    <CardHead kind="engine" badge="GGUF RUNTIME" title="llama.cpp"
      sub="Curated llama.cpp release catalog for the GGUF model family. Side-by-side versioned installs; Evo never overwrites an existing backend or activates one automatically."
      chips={<>
        {releases.length>0&&<InfoChip>latest {releases[0].tag}</InfoChip>}
        <InfoChip>{releases.length} releases</InfoChip>
        {allAssets.length>0&&<InfoChip>{withDigest}/{allAssets.length} assets with SHA-256</InfoChip>}
        <StatusChip tone={installed.length?"done":"idle"}>{installed.length?`${installed.length} installed`:"None installed"}</StatusChip>
      </>} />
    <div className="browser-card-actions">
      <button type="button" className="quiet-button" disabled={busy} onClick={()=>void refresh()}>{busy?"Working…":"Refresh release catalog"}</button>
      <button type="button" className="quiet-button" onClick={()=>setOpen(!open)}>{open?"Close":"Browse & install"}</button>
    </div>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    {open&&<div className="browser-card-detail">
      <div className="browser-detail-heading"><strong>Installed Evo-managed backends</strong><span>{installed.length} installed · none activated automatically</span></div>
      <p className="policy-note">Verified side-by-side installations. Listing a backend does not execute or activate it.</p>
      {installed.length?<div className="browser-installed">
        {installed.map(item=><div className="browser-installed-row" key={item.id}>
          <strong>{item.manifest.repository} · {item.manifest.tag}</strong>
          <small>{item.result?.executable_path||"Path unavailable"}</small>
          <span>{item.manifest.integrity_mode}</span>
          <button className="quiet-button" disabled={busy||!item.result?.executable_path} onClick={()=>void probeBackend(item)}>Approve capability probe</button>
          {capabilityEvidence[item.id]?<div className="browser-probe-evidence"><strong>Probe: {capabilityEvidence[item.id].status} · dependencies: {capabilityEvidence[item.id].dependency_status}</strong><small>{Object.entries(capabilityEvidence[item.id].capabilities).filter(([,supported])=>supported).map(([flag])=>flag.replaceAll("_"," ")).join(" · ")||"No known flags observed"}</small></div>:<span className="browser-probe-none">Not probed</span>}
        </div>)}
      </div>:<div className="empty-state">No completed Evo-managed backend installations are recorded.</div>}
      {catalog&&<div className="runtime-details">
        <label>Release<select aria-label="Backend release" value={releaseKey} disabled={busy} onChange={e=>{setReleaseKey(e.target.value);setAssetName("");setJob(null);}}>
          {releases.map(r=><option key={r.repository+":"+r.tag} value={r.repository+":"+r.tag}>{r.repository} · {r.tag}</option>)}
        </select></label>
        <label>Linux archive<select aria-label="Backend archive" value={assetName} disabled={busy||!assets.length} onChange={e=>setAssetName(e.target.value)}>
          <option value="">Select a release archive…</option>
          {assets.map(a=><option key={a.name} value={a.name}>{a.name} · {bytesLabel(a.size_bytes)} · {a.digest?"publisher digest":"no publisher digest"}</option>)}
        </select></label>
      </div>}
      {selected&&<details className="workflow-details">
        <summary>Release information <span>{selected.name} · {selected.published_at||"Publication date unavailable"}</span></summary>
        <div className="policy-note">
          <p>Upstream release page: <a href={selected.release_url} target="_blank" rel="noreferrer">{selected.release_url}</a></p>
          {assets.length===0&&<p>No supported Linux archive with a known size is available for this release.</p>}
        </div>
      </details>}
      <div className="inline-actions"><button className="quiet-button" disabled={busy||!selected||!assetName} onClick={()=>void preview()}>Prepare backend installation</button></div>
      {notice&&<div className="policy-note" role="status">{notice}</div>}
      {job&&<div className="policy-note">
        <strong>Backend preview · {job.status}</strong>
        <p>{job.manifest.repository} · {job.manifest.tag} · {job.manifest.asset_name}</p>
        <p>{bytesLabel(job.manifest.size_bytes)} · {job.manifest.integrity_mode}</p>
        <p>Install destination: <code>{job.manifest.destination}</code></p>
        <p>Manifest SHA-256: <code>{job.manifest_sha256}</code></p>
        {job.manifest.publisher_digest===null&&<p className="workspace-error">The upstream release does not publish a SHA-256 digest. Evo will calculate a local archive hash over HTTPS, but this is not publisher-authenticated integrity evidence.</p>}
        {job.status==="previewed"&&<div className="inline-actions"><button className="quiet-button" disabled={busy} onClick={()=>void approve()}>Approve side-by-side installation</button></div>}
        {job.status==="completed"&&<p>Installed executable: <code>{job.result?.executable_path||"Path not reported"}</code>. Runtime activation was not performed.</p>}
        {job.status==="installing"&&<>
          <p>Stage: {job.current_stage} · Downloaded: {bytesLabel(job.progress_bytes)} / {bytesLabel(job.total_bytes)}</p>
          <progress max={Math.max(1,job.total_bytes)} value={Math.min(job.progress_bytes,job.total_bytes)} />
          {job.cancel_requested?<p>Cancellation requested. Evo will stop at the next safe download or extraction boundary.</p>:<button className="quiet-button" disabled={busy} onClick={()=>void cancel()}>Request cancellation</button>}
        </>}
        {job.status!=="previewed"&&job.status!=="completed"&&<p>Installation status: {job.status}</p>}
      </div>}
      <p className="policy-note">Installation is limited to Linux x86-64 llama-server archives. Archives containing links, special files, unsafe paths, or an unexpected executable are rejected. Progress reports downloaded archive bytes; extraction is separately staged and cancellable at safe boundaries.</p>
    </div>}
  </article>;
}
type MachineServer = {endpoint:string;port:number;kind:string;model_ids:string[];owned:boolean;note:string};
type ProbeResult = {servers:MachineServer[];probed:Array<{port:number;state:string}>;probed_at:string;ownership_note:string;probe_policy:string};
type InventoryItem = {id:string;name:string;format:string;path:string;root:string;root_label:string;size_bytes:number|null;files:number;note:string|null};
type InventoryReport = {items:InventoryItem[];scanned_roots:Array<{path:string;label:string;status:string;found:number;note:string|null}>;generated_at:string;scan_policy:string};
type FitEstimate = {basis:string;q4_weight_bytes:number|null;bf16_weight_bytes:number|null;verdict:string;note:string|null};
type HfResult = {id:string;downloads:number|null;likes:number|null;tags:string[];params_total:number|null;fit_estimate:FitEstimate};
type HfSearch = {query:string;limit:number;results:HfResult[];hardware_budget:{vram_free_bytes:number|null;ram_available_bytes:number|null;gpu_name:string|null;sampled_at:string|null};generated_at:string};
type ManagedRuntimeRow = {id:string;name:string;command:string;status:string;pid:number|null;readiness_status:string;error:string};
type ProfileRow = {id:string;name:string;model:string;model_file:string;executable_path:string;allowed_arguments:string[]};
type RuntimeProposal = {proposal_id:string;expires_at:string;name:string;command:string;executable_path:string;arguments:string[];working_directory:string;limitations:string[]};

function paramsLabel(value:number):string{
  return value>=1e9?(value/1e9).toFixed(1)+"B":value>=1e6?(value/1e6).toFixed(0)+"M":value>=1e3?(value/1e3).toFixed(0)+"K":String(value);
}
function verdictTone(verdict:string):"done"|"active"|"bad"|"idle"{
  return verdict==="fits_vram"?"done":verdict==="fits_with_offload"?"active":verdict==="too_large"?"bad":"idle";
}
function verdictLabel(verdict:string):string{
  return verdict==="fits_vram"?"fits in VRAM (est.)":verdict==="fits_with_offload"?"fits with CPU offload (est.)":verdict==="too_large"?"too large for this host (est.)":"fit unknown";
}
function markForFormat(format:string):MarkKind{
  return format==="basalt"?"basalt":format==="gguf"?"gguf":format==="safetensors"||format==="bin"?"weights":format==="ollama"?"disk":"qwen";
}

// The machine sections fetch four read-only surfaces once on mount: the
// disk inventory, the loopback server probes, Evo-managed runtimes, and the
// runtime profiles that decide whether a Load gate can even open.
export function useMachineModels() {
  const [inventory,setInventory]=useState<InventoryReport|null>(null);
  const [inventoryError,setInventoryError]=useState("");
  const [probe,setProbe]=useState<ProbeResult|null>(null);
  const [probeError,setProbeError]=useState("");
  const [runtimes,setRuntimes]=useState<ManagedRuntimeRow[]>([]);
  const [profiles,setProfiles]=useState<ProfileRow[]>([]);
  const [actionError,setActionError]=useState("");
  const [busy,setBusy]=useState(false);
  const refresh=useCallback(async()=>{
    setBusy(true);setActionError("");
    const [inv,prb,rt,pf]=await Promise.allSettled([
      api<InventoryReport>("/hardware/model-inventory"),
      api<ProbeResult>("/hardware/local-model-servers"),
      api<{items:ManagedRuntimeRow[]}>("/hardware/managed-runtimes"),
      api<ProfileRow[]>("/hardware/profiles"),
    ]);
    if(inv.status==="fulfilled"){setInventory(inv.value);setInventoryError("");}
    else setInventoryError(inv.reason instanceof Error?inv.reason.message:String(inv.reason));
    if(prb.status==="fulfilled"){setProbe(prb.value);setProbeError("");}
    else setProbeError(prb.reason instanceof Error?prb.reason.message:String(prb.reason));
    if(rt.status==="fulfilled")setRuntimes(rt.value.items||[]);
    if(pf.status==="fulfilled")setProfiles(pf.value||[]);
    setBusy(false);
  },[]);
  useEffect(()=>{void refresh();},[refresh]);
  async function stopRuntime(id:string,name:string){
    if(!window.confirm("Stop the Evo-managed runtime \""+name+"\"?\n\nEvo only signals process groups it started itself."))return;
    setBusy(true);setActionError("");
    try{
      await api("/hardware/managed-runtimes/"+encodeURIComponent(id)+"/stop",json({}));
      await refresh();
      setBusy(false);
    }catch(e){setActionError(e instanceof Error?e.message:String(e));setBusy(false);}
  }
  return {inventory,inventoryError,probe,probeError,runtimes,profiles,actionError,busy,refresh,stopRuntime};
}
type MachineModels = ReturnType<typeof useMachineModels>;

// A Load gate can only open when a saved runtime profile already covers the
// model file (executable + allowed arguments are the profile's policy). With
// no matching profile the button says so honestly instead of inventing a
// launch path; profile creation lives in Runtime → Profiles.
function matchingProfile(profiles:ProfileRow[],item:InventoryItem):ProfileRow|null{
  const prefix=item.path.endsWith("/")?item.path:item.path+"/";
  return profiles.find(p=>{const mf=p.model_file||"";return mf!==""&&(mf===item.path||mf.startsWith(prefix));})||null;
}

function LoadControl({item,profiles,busy,onDone}:{item:InventoryItem;profiles:ProfileRow[];busy:boolean;onDone:()=>void}){
  const [proposal,setProposal]=useState<RuntimeProposal|null>(null);
  const [error,setError]=useState("");
  const [working,setWorking]=useState(false);
  const profile=matchingProfile(profiles,item);
  if(!profile)return <div className="load-control">
    <button type="button" className="quiet-button" disabled>Load</button>
    <small className="load-note">No runtime profile launches this model</small>
  </div>;
  const profileId=profile.id;
  async function propose(){
    setWorking(true);setError("");
    const directory=item.path.toLowerCase().endsWith(".basalt")?item.path.split("/").slice(0,-1).join("/"):item.path;
    try{
      setProposal(await api<RuntimeProposal>("/hardware/managed-runtimes/proposals",json({
        name:("Evo · "+item.name).slice(0,120),working_directory:directory,profile_id:profileId,
      })));
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setWorking(false);}
  }
  async function confirmLaunch(){
    if(!proposal)return;
    if(!window.confirm("Launch "+item.name+" as an Evo-managed runtime?\n\nCommand: "+proposal.executable_path+"\nArguments: "+proposal.arguments.join(" ")+"\nWorking directory: "+proposal.working_directory+"\n\nEvo starts the process group, keeps full stop control, and rechecks admission at approval."))return;
    setWorking(true);setError("");
    try{
      await api("/hardware/managed-runtimes/confirm",json({proposal_id:proposal.proposal_id,approved:true}));
      setProposal(null);onDone();
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setWorking(false);}
  }
  if(proposal)return <div className="load-control load-proposal">
    <strong>Launch preview · {proposal.name}</strong>
    <small><code>{proposal.executable_path} {proposal.arguments.join(" ")}</code></small>
    <small>Working directory: {proposal.working_directory}</small>
    {proposal.limitations.map(l=><small key={l}>{l}</small>)}
    <div className="inline-actions">
      <button type="button" className="primary-button" disabled={working} onClick={()=>void confirmLaunch()}>Approve launch</button>
      <button type="button" className="quiet-button" disabled={working} onClick={()=>setProposal(null)}>Discard</button>
    </div>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
  </div>;
  return <div className="load-control">
    <button type="button" className="quiet-button" disabled={working} onClick={()=>void propose()}>Load</button>
    {error&&<small className="load-note">{error}</small>}
  </div>;
}

function RunningSection({machine}:{machine:MachineModels}){
  return <section className="machine-section" data-section="running">
    <div className="machine-section-head">
      <div><h2>Running models</h2><p>Evo-managed runtimes and other local model servers, probed read-only on loopback.</p></div>
      <button type="button" className="quiet-button" disabled={machine.busy} onClick={()=>void machine.refresh()}>{machine.busy?"Working…":"Refresh"}</button>
    </div>
    <div className="running-list">
      {machine.runtimes.length===0&&<div className="empty-state">No Evo-managed runtimes are recorded. Load an installed model above, or use the Evo-managed acquisition workflows below.</div>}
      {machine.runtimes.map(rt=><div className="running-row" key={rt.id}>
        <BrowserMark kind="engine"/>
        <div className="running-id"><strong>{rt.name}</strong><small>{rt.command} · pid {rt.pid==null?"—":rt.pid} · {rt.readiness_status||"no readiness probe"}</small></div>
        <span className="owned-chip">Evo-managed</span>
        <StatusChip tone={rt.status==="running"?"done":rt.status==="failed"?"bad":"idle"}>{rt.status}</StatusChip>
        {rt.status==="running"&&<button type="button" className="quiet-button" disabled={machine.busy} onClick={()=>void machine.stopRuntime(rt.id,rt.name)}>Stop</button>}
      </div>)}
      {(machine.probe?.servers||[]).map(s=><div className="running-row external" key={s.endpoint} title={s.note}>
        <BrowserMark kind="disk"/>
        <div className="running-id"><strong>{s.model_ids.join(", ")||"Model server"}</strong><small>{s.endpoint} · {s.kind.replaceAll("_"," ")}</small></div>
        <span className="external-chip">not Evo-managed</span>
      </div>)}
    </div>
    {machine.probeError&&<div className="workspace-error" role="alert">{machine.probeError}</div>}
    {machine.actionError&&<div className="workspace-error" role="alert">{machine.actionError}</div>}
    <p className="policy-note">Servers Evo did not start are shown with their identity and endpoint. Evo will not signal processes it does not own; models started through Evo keep full start/stop control.</p>
  </section>;
}
function InstalledSection({machine}:{machine:MachineModels}){
  const grouped:Record<string,InventoryItem[]>={};
  for(const item of machine.inventory?.items||[]){(grouped[item.root_label]??=[]).push(item);}
  const roots=Object.keys(grouped);
  return <section className="machine-section" data-section="installed">
    <div className="machine-section-head">
      <div><h2>Installed models</h2><p>Known locations scanned on this machine — read-only; nothing is modified or hashed.</p></div>
      <button type="button" className="quiet-button" disabled={machine.busy} onClick={()=>void machine.refresh()}>{machine.busy?"Working…":"Refresh"}</button>
    </div>
    {machine.inventory&&<div className="browser-context" aria-label="Scan scope">
      {machine.inventory.scanned_roots.map(r=><InfoChip key={r.label+r.path}>{r.label}: {r.status==="missing"?"not present":r.found+" found"}</InfoChip>)}
      <InfoChip>{machine.inventory.items.length} models · {new Date(machine.inventory.generated_at).toLocaleTimeString()}</InfoChip>
    </div>}
    {machine.inventoryError&&<div className="workspace-error" role="alert">{machine.inventoryError}</div>}
    {roots.length===0&&!machine.inventoryError&&<div className="empty-state">No installed models were found in the scanned locations.</div>}
    {roots.map(label=><div className="inventory-group" key={label}>
      <div className="inventory-root">{label}</div>
      {grouped[label].map(item=><div className="inventory-row" key={item.id}>
        <BrowserMark kind={markForFormat(item.format)}/>
        <div className="inventory-id"><strong>{item.name}</strong><small>{item.path}</small>{item.note&&<small className="inventory-note">{item.note}</small>}</div>
        <InfoChip>{item.format}</InfoChip>
        <InfoChip>{item.size_bytes==null?"size unknown":bytesLabel(item.size_bytes)}</InfoChip>
        {item.files>1&&<InfoChip>{item.files} files</InfoChip>}
        <LoadControl item={item} profiles={machine.profiles} busy={machine.busy} onDone={()=>void machine.refresh()}/>
      </div>)}
    </div>)}
    <p className="policy-note">{machine.inventory?.scan_policy||"Read-only scan."} To start a model through Evo, its model file must be covered by a runtime profile (Runtime → Profiles), or acquired through the Evo-managed workflows below.</p>
  </section>;
}

const HF_SUGGESTIONS=["qwen","llama","mistral","embed"];
function BrowseSection(){
  const [query,setQuery]=useState("");
  const [result,setResult]=useState<HfSearch|null>(null);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  async function search(next:string){
    const q=next.trim();if(!q)return;
    setBusy(true);setError("");
    try{
      setResult(await api<HfSearch>("/hardware/hf-search?q="+encodeURIComponent(q)+"&limit=12"));
      setQuery(q);
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  const budget=result?.hardware_budget;
  return <section className="machine-section" data-section="browse">
    <div className="machine-section-head">
      <div><h2>Browse HuggingFace</h2><p>Models from the public HuggingFace catalog, with hardware-fit estimates for this machine.</p></div>
    </div>
    <form className="browse-search" onSubmit={e=>{e.preventDefault();void search(query);}}>
      <input aria-label="HuggingFace search" placeholder="Search HuggingFace models…" value={query} onChange={e=>setQuery(e.target.value)} disabled={busy}/>
      <button type="submit" className="quiet-button" disabled={busy||!query.trim()}>{busy?"Searching…":"Search"}</button>
    </form>
    <div className="browse-suggestions">{HF_SUGGESTIONS.map(s=><button key={s} type="button" className="quiet-button" disabled={busy} onClick={()=>void search(s)}>{s}</button>)}</div>
    {budget&&budget.gpu_name&&<div className="browser-context" aria-label="Hardware budget">
      <InfoChip>GPU {budget.gpu_name}</InfoChip>
      <InfoChip>Free VRAM {budget.vram_free_bytes==null?"unknown":bytesLabel(budget.vram_free_bytes)}</InfoChip>
      <InfoChip>RAM available {budget.ram_available_bytes==null?"unknown":bytesLabel(budget.ram_available_bytes)}</InfoChip>
      <InfoChip>{new Date(budget.sampled_at||Date.now()).toLocaleTimeString()}</InfoChip>
    </div>}
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    {(result?.results||[]).map(r=><div className="browse-row" key={r.id}>
      <BrowserMark kind={r.tags.some(t=>t.toLowerCase()==="gguf")?"gguf":"weights"}/>
      <div className="browse-id"><strong>{r.id}</strong><small>{[r.downloads==null?null:r.downloads.toLocaleString()+" downloads",r.likes==null?null:r.likes.toLocaleString()+" likes"].filter(Boolean).join(" · ")}</small></div>
      {r.tags.slice(0,3).map(t=><InfoChip key={t}>{t}</InfoChip>)}
      {r.params_total!=null&&<InfoChip>{paramsLabel(r.params_total)} params</InfoChip>}
      <StatusChip tone={verdictTone(r.fit_estimate.verdict)}>{verdictLabel(r.fit_estimate.verdict)}</StatusChip>
      <a className="quiet-button browse-link" href={"https://huggingface.co/"+r.id} target="_blank" rel="noreferrer">Open on HuggingFace</a>
    </div>)}
    {result&&result.results.length===0&&<div className="empty-state">No HuggingFace models matched “{result.query}”.</div>}
    <p className="policy-note">Evo does not download arbitrary HuggingFace models yet — this browser links out to the repository page. Fit chips are estimates: weights only, no KV cache or runtime overhead. Downloading through Evo remains an approval-gated workflow in the acquisition disclosure below.</p>
  </section>;
}

// The two M2 acquisition chains fold into one collapsed disclosure: the
// gates and confirm payloads are untouched, the page identity is not.
function AcquisitionDisclosure({discovery,discoveryError,discoveryBusy,onRefreshDiscovery,flow}:ModelsBrowserProps){
  return <details className="model-browser acquisition-disclosure">
    <summary>Evo-managed acquisition <span>approval-gated downloads and deployments</span></summary>
    <div className="browser-heading">
      <div><p>Evo's discovery pins the Qwen4-35B-A3B family; additional model wiring appears here as it is added. Browsing is read-only; every acquisition and launch keeps its approval gates.</p></div>
      <button type="button" className="quiet-button" disabled={discoveryBusy} onClick={onRefreshDiscovery}>{discoveryBusy?"Discovering…":"Refresh discovery"}</button>
    </div>
    {discovery&&<div className="browser-context" aria-label="Discovery context">
      <InfoChip>GPU {discovery.hardware.gpu_name||"unknown"}</InfoChip>
      <InfoChip>Destination free {bytesLabel(discovery.destination.free_bytes)}</InfoChip>
      <InfoChip>Discovered {new Date(discovery.generated_at).toLocaleTimeString()}</InfoChip>
    </div>}
    <div className="model-browser-grid">
      <NativeModelCard flow={flow}/>
      <GgufModelCard discovery={discovery} discoveryError={discoveryError}/>
    </div>
  </details>;
}

type ModelsBrowserProps = {
  discovery:DiscoveryReport|null;
  discoveryError:string;
  discoveryBusy:boolean;
  onRefreshDiscovery:()=>void;
  flow:BasaltFlow;
};
export function ModelsBrowser({discovery,discoveryError,discoveryBusy,onRefreshDiscovery,flow}:ModelsBrowserProps) {
  const machine=useMachineModels();
  return <div className="model-machine">
    <RunningSection machine={machine}/>
    <InstalledSection machine={machine}/>
    <BrowseSection/>
    <AcquisitionDisclosure discovery={discovery} discoveryError={discoveryError} discoveryBusy={discoveryBusy} onRefreshDiscovery={onRefreshDiscovery} flow={flow}/>
    <div className="policy-note">Scanning, probing, and browsing are read-only. Installing, downloading, launching, and stopping each keep their review and approval gates.</div>
  </div>;
}

type BackendsBrowserProps = {discovery:DiscoveryReport|null;discoveryError:string;flow:BasaltFlow};
export function BackendsBrowser({discovery,discoveryError,flow}:BackendsBrowserProps) {
  const locals=discovery?.backends||[];
  return <div className="backend-browser">
    <div className="browser-heading">
      <div><h2>Backend browser</h2><p>Inference engines that can serve Evo's models. Installing a backend never overwrites an existing one or activates anything automatically.</p></div>
    </div>
    <div className="model-browser-grid">
      <BasaltBackendCard flow={flow}/>
      <LlamacppBackendCard/>
    </div>
    {discoveryError&&<div className="workspace-error" role="alert">{discoveryError}</div>}
    {locals.length>0&&<section className="browser-local">
      <div className="browser-detail-heading"><strong>Found on this machine</strong><span>discovered candidates · not Evo-managed</span></div>
      <div className="local-backend-list">
        {locals.map(b=><div className="local-backend-row" key={b.path}>
          <BrowserMark kind="disk"/>
          <div className="local-backend-id"><strong>{b.path.split("/").pop()}</strong><small>{b.configured_candidate||b.path}</small></div>
          <StatusChip tone={b.sha256?"done":"idle"}>{b.sha256?"SHA-256 recorded":"hash unavailable"}</StatusChip>
          <span className="local-backend-note">not Evo-managed</span>
        </div>)}
      </div>
      <p className="policy-note">These binaries were discovered on this machine. Evo treats them as compatibility candidates only; installing and activating an Evo-managed backend remains a separate approval-gated workflow.</p>
    </section>}
  </div>;
}