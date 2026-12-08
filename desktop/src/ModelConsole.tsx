import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";

// M4 console (user directive 2026-12-08): "just select a model I have, select
// a backend and run them, with all the settings hidden... start and stop
// whatever model is running whether Evo started it or not." This file is a
// self-contained control surface: one hero, two pickers, one RUN/STOP action,
// and a running strip. Hardware detail, acquisition chains and the HuggingFace
// browser stay behind the single Settings disclosure in ModelsBrowser.tsx.
// Per-file helpers follow the established workspace-file pattern; no new
// dependency and no import cycle with the acquisition cards.

const API = (import.meta.env.VITE_EVO_API_BASE || "http://127.0.0.1:8765/api/v1").replace(/\/$/, "");
async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers ?? {});
  headers.set("X-Evo-Request", "1");
  const response = await fetch(API + path, { ...init, headers });
  if (!response.ok) {
    let detail = response.statusText || "Request failed";
    try {
      const body = await response.json();
      detail = body?.detail || body?.message || detail;
    } catch { /* non-JSON error */ }
    throw new Error(`Evo API error (${response.status}): ${typeof detail === "string" ? detail : JSON.stringify(detail)}`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
const json = (value: unknown): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value),
});
const bytesLabel = (value: number | null | undefined) =>
  value == null ? "size unknown" : value >= 1024 ** 3 ? (value / 1024 ** 3).toFixed(1) + " GiB"
    : value >= 1024 ** 2 ? (value / 1024 ** 2).toFixed(0) + " MiB" : value + " B";

type InventoryItem = {id:string;name:string;format:string;path:string;root_label:string;size_bytes:number|null;files:number};
type InventoryReport = {items:InventoryItem[];scanned_roots:Array<{label:string;status:string;found:number}>;generated_at:string};
type ProbeResult = {servers:Array<{endpoint:string;port:number;kind:string;model_ids:string[];owned:boolean;note:string}>};
type RuntimeRow = {id:string;name:string;status:string;pid:number|null};
type BackendOption = {id:string;name:string;available:boolean;detail:string;executable_path?:string|null};
type LaunchPlan = {model_path:string;backend:string;context_size:number;port:number;argv:string[];working_directory:string;fingerprint:string};
type LaunchResult = {pid:number;endpoint:string;fingerprint:string};
type RunningEntry = {key:string;name:string;endpoint:string;port:number;owned:boolean;detail:string;runtimeId?:string};

function ConsoleMark({kind}:{kind:string}) {
  const glyphs:Record<string,ReactNode> = {
    basalt: <><path d="M12 3l7 4.5v9L12 21l-7-4.5v-9L12 3z"/><path d="M12 8l3.5 2.2v4L12 16.5 8.5 14.2v-4L12 8z" opacity=".55"/></>,
    gguf: <><rect x="4" y="4.5" width="16" height="4.2" rx="1.2"/><rect x="4" y="9.9" width="16" height="4.2" rx="1.2" opacity=".7"/><rect x="4" y="15.3" width="16" height="4.2" rx="1.2" opacity=".45"/></>,
    weights: <><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9" opacity=".55"/></>,
    ollama: <><ellipse cx="12" cy="7" rx="7" ry="3"/><path d="M5 7v10c0 1.7 3.1 3 7 3s7-1.3 7-3V7"/><path d="M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3" opacity=".55"/></>,
    engine: <><circle cx="12" cy="12" r="7.5"/><path d="M12.9 7.2L9.4 13h2.7l-.9 4.3L14.6 11h-2.6l.9-3.8z" fill="currentColor" stroke="none"/></>,
    qwen: <><circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2.4" fill="currentColor" stroke="none"/><circle cx="18.4" cy="6.4" r="1.6" fill="currentColor" stroke="none"/></>,
  };
  return <span className={"console-glyph mark-"+kind} aria-hidden="true">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">{glyphs[kind] || glyphs.qwen}</svg>
  </span>;
}
function markFor(format:string):string{
  return format==="basalt"?"basalt":format==="gguf"?"gguf":format==="safetensors"||format==="bin"?"weights":format==="ollama"?"ollama":"qwen";
}
export function ModelConsole() {
  const [inventory,setInventory]=useState<InventoryReport|null>(null);
  const [probe,setProbe]=useState<ProbeResult|null>(null);
  const [runtimes,setRuntimes]=useState<RuntimeRow[]>([]);
  const [backends,setBackends]=useState<BackendOption[]>([]);
  const [modelId,setModelId]=useState("");
  const [backendId,setBackendId]=useState("basalt");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");

  const refresh=useCallback(async()=>{
    setBusy(true);
    const [inv,prb,rt,be]=await Promise.allSettled([
      api<InventoryReport>("/hardware/model-inventory"),
      api<ProbeResult>("/hardware/local-model-servers"),
      api<{items:RuntimeRow[]}>("/hardware/managed-runtimes"),
      api<{items:BackendOption[]}>("/hardware/model-console/backends"),
    ]);
    if(inv.status==="fulfilled")setInventory(inv.value);
    else setError(inv.reason instanceof Error?inv.reason.message:String(inv.reason));
    if(prb.status==="fulfilled")setProbe(prb.value);
    if(rt.status==="fulfilled")setRuntimes(rt.value.items||[]);
    if(be.status==="fulfilled"){
      setBackends(be.value.items||[]);
      const basalt=be.value.items?.find(item=>item.id==="basalt");
      if(basalt?.available)setBackendId("basalt");
      else if(be.value.items?.some(item=>item.available))setBackendId(be.value.items.find(item=>item.available)!.id);
    }
    setBusy(false);
  },[]);
  useEffect(()=>{void refresh();},[refresh]);

  const items=inventory?.items||[];
  const selected=items.find(item=>item.id===modelId)||null;
  const activeRuntimes=runtimes.filter(rt=>rt.status==="running");
  useEffect(()=>{
    if(items.length===0||selected)return;
    const preferred=items.find(item=>item.name.toLowerCase().includes("qwen4"))||items[0];
    setModelId(preferred.id);
  },[items,selected]);

  const backend=backends.find(item=>item.id===backendId)||null;
  // 256k is the pinned Qwen4/Basalt profile. It is a decision, not a setting:
  // other backends get a conservative default and both are shown on confirm.
  const contextSize=backendId==="basalt"?262144:8192;
  const running:RunningEntry[]=[
    ...activeRuntimes.map(rt=>({key:"evo-"+rt.id,name:rt.name,endpoint:"Evo-managed process group",
      port:0,owned:true,detail:rt.status+(rt.pid!=null?" · pid "+rt.pid:""),runtimeId:rt.id})),
    ...(probe?.servers||[]).map(s=>({key:"ext-"+s.endpoint,name:s.model_ids.join(", ")||s.kind,
      endpoint:s.endpoint,port:s.port,owned:false,
      detail:s.kind.replaceAll("_"," ")+" · not started by Evo"})),
  ];
  const focused=running[0]||null;

  async function run(){
    if(!selected||!backend?.available)return;
    setBusy(true);setError("");setNotice("");
    try{
      const plan=await api<LaunchPlan>("/hardware/model-console/preview",json({
        model_path:selected.path,backend:backendId,context_size:contextSize,port:8000,
        backend_executable:backend.executable_path||undefined,
      }));
      const ok=window.confirm(
        "Run "+selected.name+" on "+backend.name+"?\n\n"+
        "Command: "+plan.argv.join(" ")+"\n"+
        "Context: "+plan.context_size+" tokens\n"+
        "Endpoint: http://127.0.0.1:"+plan.port+"\n\n"+
        "Evo starts this process group under your approval and keeps stop control."
      );
      if(!ok)return;
      const result=await api<LaunchResult>("/hardware/model-console/launch",json({
        model_path:plan.model_path,backend:plan.backend,context_size:plan.context_size,
        port:plan.port,backend_executable:backend.executable_path||undefined,
        fingerprint:plan.fingerprint,approved:true,
      }));
      setNotice("Launched "+selected.name+" · pid "+result.pid+" · loading on "+result.endpoint);
      await refresh();
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }

  async function stop(entry:RunningEntry){
    const ok=window.confirm(
      "Stop "+entry.name+"?\n\n"+(entry.owned
        ? "Evo will stop this runtime and its verified child process group."
        : "Evo did not start this server. It will verify the exact PID owning "+entry.endpoint+
          " and send SIGTERM to that one process only.")
    );
    if(!ok)return;
    setBusy(true);setError("");setNotice("");
    try{
      const result=await api<{stopped:boolean;pid?:number}>("/hardware/model-console/stop",json({
        port:entry.port,confirmed:!entry.owned,runtime_id:entry.runtimeId||undefined,
      }));
      setNotice(result.stopped?"Stopped "+entry.name:"Signal sent to "+entry.name+" — verify before retrying");
      await refresh();
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  return <section className="console" data-section="console">
    <div className="console-hero">
      <div className="console-aura" aria-hidden="true"/>
      <div className="console-hero-mark"><ConsoleMark kind={selected?markFor(selected.format):"qwen"}/></div>
      <div className="console-hero-copy">
        <div className="console-eyebrow">MODEL CONSOLE <span>· LOCAL</span></div>
        <h2>{selected?.name||"No model installed"}</h2>
        <div className="console-hero-meta">
          <span>{selected?selected.format:"—"}</span>
          <span>{bytesLabel(selected?.size_bytes)}</span>
          <span>{backend?.name||"no backend"}</span>
          <span>{contextSize.toLocaleString()} ctx</span>
        </div>
      </div>
      <div className={"console-status"+(focused?" live":"")}>
        <span className="console-pulse" aria-hidden="true"/>{focused?"RUNNING":"READY"}
      </div>
      <button type="button" className={"console-action"+(focused?" stop":"")}
        disabled={busy||!selected||!backend?.available}
        onClick={()=>void (focused?stop(focused):run())}>
        {busy?"WORKING…":focused?"STOP":"RUN"}
      </button>
    </div>
    {running.length>0&&<div className="console-running">
      <div className="console-running-head">Running <span>{running.length}</span></div>
      {running.map(entry=><div className="console-run-row" key={entry.key}>
        <span className={"console-run-dot"+(entry.owned?" owned":"")} aria-hidden="true"/>
        <div className="console-run-copy"><strong>{entry.name}</strong><small>{entry.endpoint} · {entry.detail}</small></div>
        <button type="button" className="console-row-stop" disabled={busy} onClick={()=>void stop(entry)}>Stop</button>
      </div>)}
    </div>}
    <div className="console-pickers">
      <div className="console-picker">
        <div className="console-picker-head"><h3>Model</h3><span>{items.length} installed</span></div>
        <div className="console-tiles">
          {items.map(item=><button type="button" key={item.id}
            className={"console-tile"+(item.id===modelId?" selected":"")}
            onClick={()=>{setModelId(item.id);setNotice("");}}>
            <ConsoleMark kind={markFor(item.format)}/>
            <strong>{item.name}</strong><small>{bytesLabel(item.size_bytes)}</small>
          </button>)}
        </div>
      </div>
      <div className="console-picker">
        <div className="console-picker-head"><h3>Backend</h3><span>available engines</span></div>
        <div className="console-tiles">
          {backends.map(item=><button type="button" key={item.id} disabled={!item.available}
            className={"console-tile"+(item.id===backendId?" selected":"")}
            title={item.detail}
            onClick={()=>{setBackendId(item.id);setNotice("");}}>
            <ConsoleMark kind={item.id==="basalt"?"basalt":"engine"}/>
            <strong>{item.name}</strong><small>{item.available?"available":"not installed"}</small>
          </button>)}
        </div>
      </div>
    </div>
    {notice&&<div className="console-notice" role="status">{notice}</div>}
    {error&&<div className="workspace-error" role="alert">{error}</div>}
  </section>;
}