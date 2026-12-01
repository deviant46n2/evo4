"""Safe, advisory-only resource intelligence for Evo."""
from pathlib import Path
import math
import time

RUNTIMES = {"llama-server":"llama.cpp", "ollama":"ollama", "vllm":"vLLM",
            "lmstudio":"LM Studio", "lm-studio":"LM Studio", "aphrodite":"Aphrodite"}


def _finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False

def discover_runtimes(gpu_processes=None, configured=None, proc_root="/proc"):
    """Identify process names only. Never read argv, environ or command-line secrets."""
    found=[]
    try: entries=list(Path(proc_root).iterdir())
    except OSError: entries=[]
    gpu={int(p["pid"]):p for p in (gpu_processes or []) if str(p.get("pid","")).isdigit()}
    for entry in entries:
        if not entry.name.isdigit(): continue
        try: name=(entry/"comm").read_text(encoding="utf-8").strip()
        except (OSError,UnicodeError): continue
        runtime=next((v for k,v in RUNTIMES.items() if k in name.casefold()),None)
        if not runtime: continue
        pid=int(entry.name); gp=gpu.get(pid)
        found.append({"pid":pid,"name":name[:100],"runtime":runtime,
                      "gpu_process":bool(gp),
                      "gpu_memory_used_mib":gp.get("memory_used_mib") if gp else None,
                      # A process comm name is only a heuristic classification;
                      # it does not prove executable identity or Evo ownership.
                      "identity_verified":False,
                      "identity_confidence":"heuristic",
                      "ownership":"unverified"})
    return {"discovered_at":time.time(),"processes":found,"configured_endpoint":configured or {},
            "limitations":["Process-name recognition is heuristic.",
            "Configured endpoint ownership is not inferred from process identity.",
            "Arguments and environment variables are never read or returned."]}

def kv_cache_estimate_mib(context_size,layers,kv_heads,head_dim,key_bytes=2,value_bytes=2,safety_factor=1.15):
    values=(context_size,layers,kv_heads,head_dim,key_bytes,value_bytes)
    if any(not isinstance(v,int) or isinstance(v,bool) or v<=0 for v in values):
        raise ValueError("KV estimate inputs must be positive integers")
    if not isinstance(safety_factor,(int,float)) or not 1<=safety_factor<=2:
        raise ValueError("safety_factor must be between 1 and 2")
    return round(context_size*layers*kv_heads*head_dim*(key_bytes+value_bytes)/1048576*safety_factor,1)

def estimate_runtime(profile,sample):
    dims=(profile.get("context_size"),profile.get("layers"),profile.get("kv_heads"),
          profile.get("head_dim"),profile.get("key_bytes",2),profile.get("value_bytes",2))
    kv=kv_cache_estimate_mib(*dims) if all(isinstance(v,int) and not isinstance(v,bool) and v>0 for v in dims) else None
    size=profile.get("model_file_bytes")
    weights=round(size/1048576,1) if isinstance(size,int) and size>0 else None
    vram=None
    if _finite_number(sample.get("gpu_memory_total_mib")) and sample["gpu_memory_total_mib"] > 0 and _finite_number(sample.get("gpu_memory_used_mib")) and sample["gpu_memory_used_mib"] >= 0:
        vram=max(0,sample["gpu_memory_total_mib"]-sample["gpu_memory_used_mib"])
    ram=sample.get("ram_available_bytes")
    if not _finite_number(ram) or ram < 0:
        ram = None
    return {"model_file_mib":weights,"model_weights_mib":weights,
      "kv_cache_mib_estimate":kv,
      "kv_cache_method":"architecture-derived K+V estimate with 15% margin" if kv is not None else "unknown: supply architecture dimensions and KV element sizes",
      "vram_free_mib":vram,"ram_free_mib":round(ram/1048576,1) if isinstance(ram,(int,float)) else None,
      "fit_assessment":"unknown",
      "warnings":["Weights are not equivalent to GPU residency; runtime buffers, CUDA allocations, fragmentation, offload distribution and overhead are excluded."]}

def assess_workload(sample,workload,reserve_vram_mib=1024,reserve_ram_mib=2048):
    """Conservative advisory gate: unknown background demand is never treated as free."""
    kind=workload.get("kind","background")
    interactive=kind in {"chat","interactive"}
    gpu_value=workload.get("gpu_heavy")
    # Unless explicitly declared CPU-only, background work is assumed GPU-heavy.
    gpu=bool(not interactive if gpu_value is None else gpu_value)
    demand=workload.get("estimated_vram_mib")
    ram_demand=workload.get("estimated_ram_mib")
    total=sample.get("gpu_memory_total_mib")
    used=sample.get("gpu_memory_used_mib")
    free_vram=None
    if (_finite_number(total) and total > 0 and _finite_number(used) and used >= 0):
        free_vram=max(0,total-used)
    ram_bytes=sample.get("ram_available_bytes")
    free_ram=(ram_bytes/1048576 if _finite_number(ram_bytes) and ram_bytes >= 0 else None)
    reasons=[]
    decision="allow"
    cpu_demand = workload.get("estimated_cpu_cores")
    observed_cpu_available = None
    cpu_reserve_cores = 1.0
    if not interactive and cpu_demand is not None:
        logical_cores = sample.get("cpu_logical_cores")
        cpu_percent = sample.get("cpu_utilization_percent")
        reserved_cpu = sample.get("scheduler_reserved_cpu_cores", 0.0)
        if (not isinstance(logical_cores, int) or isinstance(logical_cores, bool) or logical_cores <= 0
                or not _finite_number(cpu_percent) or not 0 <= cpu_percent <= 100
                or not _finite_number(reserved_cpu) or reserved_cpu < 0
                or not _finite_number(cpu_demand) or cpu_demand < 0):
            decision="unknown"
            reasons.append("CPU demand or host CPU capacity telemetry is unknown or invalid.")
        else:
            observed_cpu_available = max(0.0, logical_cores * (1.0 - cpu_percent / 100.0) - reserved_cpu)
            if observed_cpu_available - cpu_reserve_cores < cpu_demand:
                decision="defer"
                reasons.append("Estimated CPU demand would consume the protected CPU reserve.")
            else:
                reasons.append("Estimated CPU demand fits observed headroom after reservations and the one-core desktop reserve.")
    if not interactive and (not _finite_number(reserve_vram_mib) or reserve_vram_mib < 0
                            or not _finite_number(reserve_ram_mib) or reserve_ram_mib < 0):
        decision="unknown"
        reasons.append("Protected resource reserves are invalid or unknown.")
    if interactive:
        reasons.append("Interactive work is prioritized; this advisory check never preempts other processes.")
    elif decision == "allow":
        # Host RAM is relevant to every background workload, including CPU-only work.
        if free_ram is None or not _finite_number(ram_demand) or ram_demand < 0:
            decision="unknown"
            reasons.append("Host RAM headroom or workload RAM estimate is unknown.")
        elif free_ram-reserve_ram_mib<ram_demand:
            decision="defer"
            reasons.append("Estimated RAM demand would consume the protected reserve.")
        if decision=="allow" and gpu:
            if free_vram is None or not _finite_number(demand) or demand < 0:
                decision="unknown"
                reasons.append("GPU headroom or workload VRAM estimate is unknown.")
            elif free_vram-reserve_vram_mib<demand:
                decision="defer"
                reasons.append("Estimated VRAM demand would consume the protected reserve.")
        if decision=="allow":
            temperature=sample.get("gpu_temperature_c")
            ram_percent=sample.get("ram_used_percent")
            if _finite_number(temperature) and temperature>=85:
                decision="defer"
                reasons.append("GPU temperature is at or above 85°C.")
            elif _finite_number(ram_percent) and ram_percent>=90:
                decision="defer"
                reasons.append("System RAM usage is at or above 90%.")
            else:
                reasons.append("Observed headroom clears configured reserves; this remains advisory, not a guarantee.")
    return {"decision":decision,"priority":100 if interactive else 10,
      "preemption":False,"process_actions":False,"reasons":reasons,
      "observed_vram_free_mib":free_vram,"observed_ram_free_mib":free_ram,"observed_cpu_available_cores":observed_cpu_available,"protected_cpu_reserve_cores":cpu_reserve_cores,"estimated_cpu_cores":cpu_demand}

PROFILE_SCHEMA="""CREATE TABLE IF NOT EXISTS runtime_profiles (
 id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, model TEXT NOT NULL DEFAULT '',
 model_file TEXT NOT NULL DEFAULT '', runtime TEXT NOT NULL DEFAULT '', context_size INTEGER,
 layers INTEGER, kv_heads INTEGER, head_dim INTEGER,
 key_bytes INTEGER NOT NULL DEFAULT 2, value_bytes INTEGER NOT NULL DEFAULT 2,
 resident_vram_mib REAL, estimated_ram_mib REAL, estimated_cpu_cores REAL,
 gpu_layers TEXT NOT NULL DEFAULT '', kv_cache_k TEXT NOT NULL DEFAULT '', kv_cache_v TEXT NOT NULL DEFAULT '',
 batch_size INTEGER, ubatch_size INTEGER, notes TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"""

def initialize_profiles(connection):
    connection.execute(PROFILE_SCHEMA)
    # Existing profiles predate architecture-aware KV-cache estimates. Add the
    # metadata columns in place so saved user profiles and their IDs survive.
    columns = {row[1] for row in connection.execute("PRAGMA table_info(runtime_profiles)")}
    additions = (
        ("layers", "INTEGER"),
        ("kv_heads", "INTEGER"),
        ("head_dim", "INTEGER"),
        ("key_bytes", "INTEGER NOT NULL DEFAULT 2"),
        ("value_bytes", "INTEGER NOT NULL DEFAULT 2"),
        ("resident_vram_mib", "REAL"),
        ("estimated_ram_mib", "REAL"),
        ("estimated_cpu_cores", "REAL"),
    )
    for name, definition in additions:
        if name not in columns:
            connection.execute(f"ALTER TABLE runtime_profiles ADD COLUMN {name} {definition}")
    connection.commit()

def save_profile(connection,profile):
    import uuid
    name=str(profile.get("name","")).strip()
    if not name or len(name)>100: raise ValueError("Profile name must contain 1-100 characters")
    context=profile.get("context_size")
    if context is not None and (not isinstance(context,int) or isinstance(context,bool) or not 1<=context<=10000000):
        raise ValueError("context_size must be a positive integer")
    values={"id":str(profile.get("id") or uuid.uuid4().hex),"name":name,
      "model":str(profile.get("model",""))[:200],"model_file":str(profile.get("model_file",""))[:1000],
      "runtime":str(profile.get("runtime",""))[:100],"context_size":context,
      "layers":profile.get("layers"),"kv_heads":profile.get("kv_heads"),"head_dim":profile.get("head_dim"),
      "key_bytes":profile.get("key_bytes",2),"value_bytes":profile.get("value_bytes",2),
      "resident_vram_mib":profile.get("resident_vram_mib"),
      "estimated_ram_mib":profile.get("estimated_ram_mib"),
      "estimated_cpu_cores":profile.get("estimated_cpu_cores"),
      "gpu_layers":str(profile.get("gpu_layers",""))[:40],"kv_cache_k":str(profile.get("kv_cache_k",""))[:40],
      "kv_cache_v":str(profile.get("kv_cache_v",""))[:40],"batch_size":profile.get("batch_size"),
      "ubatch_size":profile.get("ubatch_size"),"notes":str(profile.get("notes",""))[:4000]}
    for key in ("layers","kv_heads","head_dim","key_bytes","value_bytes","batch_size","ubatch_size"):
        v=values[key]
        if v is not None and (not isinstance(v,int) or isinstance(v,bool) or not 1<=v<=10000000):
            raise ValueError(key+" must be a positive integer")
    for key in ("resident_vram_mib","estimated_ram_mib"):
        v=values[key]
        if v is not None and (not _finite_number(v) or not 0<=v<=1000000):
            raise ValueError(key+" must be between 0 and 1000000 MiB")
    cpu = values["estimated_cpu_cores"]
    if cpu is not None and (not _finite_number(cpu) or not 0 <= cpu <= 256):
        raise ValueError("estimated_cpu_cores must be between 0 and 256")
    connection.execute("""INSERT INTO runtime_profiles
      (id,name,model,model_file,runtime,context_size,layers,kv_heads,head_dim,key_bytes,value_bytes,
       resident_vram_mib,estimated_ram_mib,estimated_cpu_cores,gpu_layers,kv_cache_k,kv_cache_v,batch_size,ubatch_size,notes)
      VALUES (:id,:name,:model,:model_file,:runtime,:context_size,:layers,:kv_heads,:head_dim,:key_bytes,:value_bytes,
       :resident_vram_mib,:estimated_ram_mib,:estimated_cpu_cores,:gpu_layers,:kv_cache_k,:kv_cache_v,:batch_size,:ubatch_size,:notes)
      ON CONFLICT(id) DO UPDATE SET name=excluded.name,model=excluded.model,model_file=excluded.model_file,
      runtime=excluded.runtime,context_size=excluded.context_size,layers=excluded.layers,
      kv_heads=excluded.kv_heads,head_dim=excluded.head_dim,key_bytes=excluded.key_bytes,
      value_bytes=excluded.value_bytes,resident_vram_mib=excluded.resident_vram_mib,
      estimated_ram_mib=excluded.estimated_ram_mib,estimated_cpu_cores=excluded.estimated_cpu_cores,gpu_layers=excluded.gpu_layers,kv_cache_k=excluded.kv_cache_k,
      kv_cache_v=excluded.kv_cache_v,batch_size=excluded.batch_size,
      ubatch_size=excluded.ubatch_size,notes=excluded.notes,updated_at=CURRENT_TIMESTAMP""",values)
    connection.commit(); return values

def list_profiles(connection):
    return [dict(row) for row in connection.execute("SELECT * FROM runtime_profiles ORDER BY updated_at DESC,name").fetchall()]
