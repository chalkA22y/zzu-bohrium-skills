"""Deterministic element extraction with per-fact provenance.

Every extracted value keeps (source_id, locator, exact quote). Nothing is
invented: missing categories are reported as gaps, not filled with plausible
numbers.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .ingest import Source, load_csv

try:
    import yaml  # type: ignore
except Exception:  # pragma: no cover
    yaml = None

MAX_FACTS = 450


# ---------------------------------------------------------------- vocabularies
PARAM_KEYS = {
    "batch_size": "batch size", "train_batch_size": "train batch size",
    "eval_batch_size": "eval batch size", "per_device_train_batch_size": "per-device train batch size",
    "per_device_eval_batch_size": "per-device eval batch size", "batch": "batch size",
    "learning_rate": "learning rate", "lr": "learning rate", "init_lr": "initial learning rate",
    "weight_decay": "weight decay", "wd": "weight decay", "momentum": "momentum",
    "epochs": "epochs", "num_epochs": "epochs", "num_train_epochs": "training epochs",
    "max_epochs": "max epochs", "optimizer": "optimizer", "scheduler": "scheduler",
    "lr_scheduler": "lr scheduler", "warmup_steps": "warmup steps", "warmup_ratio": "warmup ratio",
    "dropout": "dropout", "dropout_rate": "dropout rate", "seed": "random seed",
    "random_seed": "random seed", "max_seq_len": "max sequence length",
    "max_length": "max sequence length", "seq_len": "sequence length",
    "gradient_accumulation_steps": "gradient accumulation steps",
    "grad_accum": "gradient accumulation steps", "num_layers": "number of layers",
    "n_layers": "number of layers", "hidden_size": "hidden size", "d_model": "hidden size",
    "temperature": "temperature", "top_p": "top_p", "top_k": "top_k",
    "num_workers": "dataloader workers", "workers": "dataloader workers",
    "precision": "precision", "fp16": "fp16", "bf16": "bf16", "amp": "mixed precision",
    "repeats": "repetitions", "n_repeats": "repetitions", "runs": "runs",
    "num_seeds": "number of seeds", "patience": "early-stopping patience",
    "threshold": "decision threshold", "alpha": "alpha", "beta": "beta",
    "gamma": "gamma", "lambda": "lambda", "eps": "epsilon", "epsilon": "epsilon",
    "temperature": "temperature", "duration": "duration", "concentration": "concentration",
    "ph": "pH", "volume": "volume", "dosage": "dosage", "flow_rate": "flow rate",
    "pressure": "pressure", "voltage": "voltage", "current": "current",
    "wavelength": "wavelength", "replicates": "replicates", "incubation_time": "incubation time",
}
DATASET_KEYS = {
    "dataset", "dataset_name", "data", "data_name", "corpus", "version", "dataset_version",
    "split", "splits", "train_split", "val_split", "valid_split", "test_split",
    "train_ratio", "val_ratio", "valid_ratio", "test_ratio", "num_samples", "n_samples",
    "size", "scale", "train_size", "val_size", "test_size", "preprocess", "preprocessing",
    "cohort", "participants", "subjects", "accession", "species", "strain",
}
HARDWARE_KEYS = {
    "gpu", "gpus", "gpu_model", "cpu", "cpus", "device", "devices", "memory", "ram",
    "vram", "n_gpus", "num_gpus", "nodes", "n_nodes", "cores", "accelerator", "tpu",
    "instrument", "equipment", "microscope", "sequencer", "spectrometer", "centrifuge",
    "sensor", "scanner", "analyzer",
}
SOFTWARE_KEYS = {
    "python", "python_version", "torch", "pytorch", "tensorflow", "cuda", "cudnn",
    "numpy", "transformers", "framework", "library", "docker", "image", "environment",
    "os", "package", "requirements", "version_python", "version_torch",
    "software", "r", "spss", "stata", "matlab", "imagej", "fiji", "library",
}
BASELINE_KEYS = {"baseline", "baselines", "baseline_model", "baseline_name", "control", "reference"}
METRIC_KEYS = {
    "accuracy", "acc", "f1", "f1_score", "precision", "recall", "auc", "roc_auc",
    "bleu", "rouge", "rouge_l", "perplexity", "ppl", "mse", "mae", "rmse", "loss",
    "top1", "top5", "cer", "wer", "iou", "dice", "map", "ndcg", "exact_match", "em",
    "sensitivity", "specificity", "correlation", "r2", "balanced_accuracy", "log_loss",
}
NOISE_NAME_PREFIXES = (
    "table", "figure", "fig", "tab", "eq", "equation", "section", "chapter",
    "appendix", "algorithm", "listing", "arxiv", "doi", "isbn", "url", "http",
    "preprint", "page", "footnote", "reference", "citation", "abstract",
)


def _noise_name(name: str) -> bool:
    n = canon(name)
    return any(n == p or n.startswith(p + "_") for p in NOISE_NAME_PREFIXES)


def _source_level(kind: str, notes: str) -> str:
    n = (notes or "").lower()
    if "run command" in n:
        return "L2"
    if "cli default" in n or "code constant" in n:
        return "L6"
    if kind == "log":
        return "L1"
    if kind == "config":
        return "L3"
    if kind == "code":
        return "L6"
    return "L4"


def _printable_value(v: str) -> bool:
    if not v:
        return False
    if len(v) > 160:
        return False
    good = 0
    for ch in v:
        if ch.isalnum() or ch in " .,:%/+-()[]{}_=<>°µ±×~'\"“”‘’–—":
            good += 1
        elif ord(ch) >= 0x2E80:          # CJK and other CJK-like scripts
            good += 1
    return good / max(1, len(v)) >= 0.6


LIMIT_WORDS = [
    "limitation", "limitations", "limited", "constraint", "caveat", "only applies",
    "fails when", "failure case", "does not", "cannot", "assumption", "scope",
    "局限", "限制", "不足", "仅适用", "不能", "无法", "失败", "假设", "适用范围", "缺陷",
]
COMMAND_STARTS = ("$ ", "python ", "python3 ", "torchrun", "accelerate launch", "bash ",
                  "sh ", "make ", "conda ", "pip ", "docker run", "git ", "deepspeed ",
                  "nohup ", "sbatch ", "mpirun ")
SEED_WORDS = ["random seed", "seed", "随机种子", "种子"]
NL_PARAM_PATTERNS = [
    (r"(?:batch[\s_]*size|batchsize|批大小|批尺寸|批量大小)\s*(?:of|is|was|set\s*to|设为|为|是|=|:|：)?\s*(\d{1,7})", "batch_size"),
    (r"(?:learning[\s_]*rate|\blr\b|学习率)\s*(?:of|is|was|set\s*to|设为|为|是|=|:|：)?\s*([0-9]+(?:\.[0-9]+)?(?:[eE][-+]?\d+)?)", "learning_rate"),
    (r"(?:weight[\s_]*decay|权重衰减)\s*(?:of|is|was|set\s*to|设为|为|是|=|:|：)?\s*([0-9]+(?:\.[0-9]+)?(?:[eE][-+]?\d+)?)", "weight_decay"),
    (r"(?:dropout|丢弃率)\s*(?:of|is|was|set\s*to|设为|为|是|=|:|：)?\s*([0-9]+(?:\.[0-9]+)?)", "dropout"),
    (r"(\d{1,5})\s*(?:training\s*)?epochs?\b", "epochs"),
    (r"(?:epochs?|训练轮数|轮数)\s*(?:of|is|was|set\s*to|设为|为|是|=|:|：)?\s*(\d{1,5})", "epochs"),
    (r"(?:hidden[\s_]*size|隐藏层维度)\s*(?:of|is|was|set\s*to|设为|为|是|=|:|：)?\s*(\d{1,6})", "hidden_size"),
    (r"(\d{1,3})\s*(?:layers?|层)\b", "num_layers"),
    (r"(?:warmup|预热)\s*(?:of|is|was|set\s*to|设为|为|是|=|:|：)?\s*(\d{1,6})", "warmup_steps"),
    (r"(?:repeated|repeats?|runs?)\s*(?:for|over)?\s*(\d{1,3})\s*(?:times|runs?)", "repeats"),
    (r"重复\s*(\d{1,3})\s*次", "repeats"),
]

SPLIT_RE = re.compile(r"(?<![\w.])(\d{1,6}(?:\.\d+)?)\s*(?::|/|：)\s*(\d{1,6}(?:\.\d+)?)"
                      r"(?:\s*(?::|/|：)\s*(\d{1,6}(?:\.\d+)?))?(?![\w.])")
NUM_RE = re.compile(r"(?<![\w.])[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?(?![\w.])")
UNIT_RE = re.compile(
    r"^\s*(ms|s|sec|secs|seconds|min|mins|minutes|h|hr|hrs|hours|day|days|"
    r"B|KB|MB|GB|TB|KiB|MiB|GiB|bytes|"
    r"epochs?|steps?|iterations?|iters?|batches?|samples?|images?|tokens?|"
    r"gpu[s]?|cpu[s]?|cores?|nodes?|layers?|heads?|params?|M|B|K|%|percent)\b",
    re.IGNORECASE)


CANON_ALIAS = {
    "lr": "learning_rate", "init_lr": "learning_rate", "wd": "weight_decay",
    "num_epochs": "epochs", "max_epochs": "epochs", "num_train_epochs": "epochs",
    "random_seed": "seed", "n_gpus": "num_gpus", "workers": "num_workers",
    "n_repeats": "repeats", "runs": "repeats", "num_seeds": "repeats",
    "valid_ratio": "val_ratio", "valid_split": "val_split",
    "model_name": "model", "dataset_name": "dataset",
}
META_KEYS = {"case_id", "id", "task_id", "title", "title_zh", "title_en", "abstract",
             "audience", "genre", "language", "output_contract", "materials", "resources",
             "tags", "difficulty", "author", "date", "created_at", "updated_at",
             "description", "task", "notes", "prompt", "instructions"}
METRIC_ALIAS = {
    "acc": "accuracy", "test_acc": "test_accuracy", "val_acc": "val_accuracy",
    "f1_score": "f1", "roc_auc": "auc", "rouge_l": "rouge", "ppl": "perplexity",
}


def canon(name: str) -> str:
    n = re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")
    return CANON_ALIAS.get(n, n)


def human(name: str) -> str:
    n = canon(name)
    if n in PARAM_KEYS:
        return PARAM_KEYS[n]
    return n.replace("_", " ")


def classify_key(name: str) -> str:
    n = canon(name)
    if n in PARAM_KEYS:
        return "parameter"
    if n in DATASET_KEYS or any(k in n for k in ("dataset", "corpus", "split", "ratio", "size",
                                                  "cohort", "participant", "subject", "accession")):
        return "dataset"
    if n in HARDWARE_KEYS or any(k in n for k in ("gpu", "cpu", "hardware", "memory", "vram",
                                                   "instrument", "equipment", "microscope",
                                                   "sequencer", "spectrometer")):
        return "hardware"
    if n in SOFTWARE_KEYS or any(k in n for k in ("torch", "python", "cuda", "cudnn",
                                                  "tensorflow", "framework", "version")):
        return "software"
    if n in BASELINE_KEYS or "baseline" in n:
        return "baseline"
    if n in METRIC_KEYS or any(n == m or n.endswith("_" + m) for m in METRIC_KEYS):
        return "metric"
    if n in {"seed", "random_seed", "seeds"} or "seed" in n:
        return "seed"
    return "other"


@dataclass
class Fact:
    fid: str
    type: str
    name: str
    value: str
    unit: str
    target: str
    source_id: str
    locator: str
    quote: str
    page: int = 1
    confidence: str = "high"     # high|medium|low
    status: str = "verified"     # verified|conflict|unverified|derived
    notes: str = ""
    canonical: str = ""
    scope: str = ""
    value_source_level: str = "L4"
    verified: bool = True
    verification: str = "not_checked"

    def public(self) -> Dict[str, Any]:
        d = asdict(self)
        return d


def _uniq_count(items: List[Dict[str, Any]], keyfn) -> int:
    seen = set()
    for it in items:
        seen.add(keyfn(it))
    return len(seen)


def _dv(it: Dict[str, Any]):
    return (it.get("canonical") or canon(it.get("name", "")), str(it.get("value", "")).lower())


@dataclass
class Extraction:
    facts: List[Fact] = field(default_factory=list)
    parameters: List[Dict[str, Any]] = field(default_factory=list)
    datasets: List[Dict[str, Any]] = field(default_factory=list)
    splits: List[Dict[str, Any]] = field(default_factory=list)
    hardware: List[Dict[str, Any]] = field(default_factory=list)
    software: List[Dict[str, Any]] = field(default_factory=list)
    seeds: List[Dict[str, Any]] = field(default_factory=list)
    baselines: List[Dict[str, Any]] = field(default_factory=list)
    metrics: List[Dict[str, Any]] = field(default_factory=list)
    commands: List[Dict[str, Any]] = field(default_factory=list)
    limitations: List[Dict[str, Any]] = field(default_factory=list)
    steps: List[Dict[str, Any]] = field(default_factory=list)
    conflicts: List[Dict[str, Any]] = field(default_factory=list)
    gaps: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    provenance_check: Dict[str, Any] = field(default_factory=dict)

    def coverage(self) -> Dict[str, Any]:
        reps = [p for p in self.parameters if p.get("canonical") in
                {"repeats", "n_repeats", "runs", "num_seeds"}]
        dataset_blob = " ".join(str(x.get("value", "")) + " " + str(x.get("quote", ""))
                                for x in (self.datasets + self.splits)).lower()
        baseline_blob = " ".join(str(x.get("value", "")) + " " + str(x.get("quote", ""))
                                 for x in self.baselines).lower()
        cats = {
            "steps": (len(self.steps), {
                "ordered_steps": bool(self.steps),
                "commands": bool(self.commands),
            }),
            "experimental_setup": (_uniq_count(self.hardware, _dv) + _uniq_count(self.software, _dv)
                                    + _uniq_count(self.seeds, _dv), {
                "hardware": bool(self.hardware),
                "software_and_environment": bool(self.software),
                "random_seed": bool(self.seeds),
                "repetitions": bool(reps),
            }),
            "parameters": (_uniq_count(self.parameters,
                                        lambda p: (p.get("canonical") or canon(p.get("name", "")),
                                                   p.get("scope") or "train")), {
                "parameter_table": bool(self.parameters),
                "sourced_rows": bool(self.parameters) and all(
                    p.get("source_id") and p.get("locator") for p in self.parameters),
            }),
            "datasets": (_uniq_count(self.datasets, _dv) + _uniq_count(self.splits, _dv), {
                "dataset_name": bool(self.datasets),
                "dataset_version": bool(re.search(r"\bversion\b|v\d+|版本", dataset_blob)),
                "size_or_preprocessing": bool(re.search(r"\b(size|samples|images|preprocess|resize|normal|"
                                                         r"规模|预处理)\b", dataset_blob)),
                "split_ratio": bool(self.splits),
                "split_randomisation": bool(re.search(r"random|seed|stratif|shuffle|随机|分层",
                                                       dataset_blob)),
            }),
            "baselines": (_uniq_count(self.baselines, _dv), {
                "baseline_object": bool(self.baselines),
                "baseline_version": bool(re.search(r"\bversion\b|v\d+|版本", baseline_blob)),
                "same_budget_or_data": bool(re.search(r"same budget|same data|same protocol|"
                                                       r"equal budget|identical|同预算|同数据|同协议",
                                                       baseline_blob)),
                "evaluation_metric": bool(self.metrics),
            }),
            "reproducibility_and_limitations": (
                _uniq_count(self.commands, _dv) + _uniq_count(self.software, _dv)
                + _uniq_count(self.limitations, _dv), {
                    "code_version": _has_code_version(self),
                    "environment": bool(self.software),
                    "commands": bool(self.commands),
                    "data_access": _has_data_access(self),
                    "limitations_or_failure_scenarios": bool(self.limitations),
                }),
        }
        out: Dict[str, Any] = {}
        for k, (count, subitems) in cats.items():
            missing = [name for name, ok in subitems.items() if not ok]
            out[k] = {
                "count": count,
                "covered": count > 0,
                "complete": not missing,
                "subitems": subitems,
                "missing_subitems": missing,
            }
        return out


_GAP_ELEMENT = {
    "dataset": "datasets", "dataset_split": "datasets", "data_access": "datasets",
    "dataset_version": "datasets", "dataset_size_preprocess": "datasets",
    "split_randomisation": "datasets",
    "hardware": "experimental_setup", "software": "experimental_setup",
    "seed": "experimental_setup", "repeats": "experimental_setup",
    "reproducibility": "reproducibility_and_limitations",
    "code_version": "reproducibility_and_limitations",
    "baseline": "baselines", "baseline_protocol": "baselines",
    "baseline_version": "baselines", "metric": "baselines", "metric_statistics": "baselines",
    "limitation": "reproducibility_and_limitations",
    "conflict": "parameters", "unreadable_pdf": "reproducibility_and_limitations",
}
_GAP_RULES = {
    "dataset": "no dataset fact extracted",
    "dataset_split": "no split fact extracted",
    "dataset_version": "dataset present but no version marker",
    "dataset_size_preprocess": "dataset present but no size/preprocess marker",
    "split_randomisation": "split present but no random/seed/stratif marker",
    "data_access": "no URL/download/path/library marker in dataset/command facts",
    "hardware": "no hardware fact extracted",
    "software": "no software fact extracted",
    "seed": "no seed fact extracted",
    "repeats": "no repeats/runs parameter extracted",
    "reproducibility": "no command fact extracted",
    "code_version": "no explicit commit/tag/release marker",
    "baseline": "no baseline fact extracted",
    "baseline_protocol": "baseline present but no same-budget/data/protocol marker",
    "baseline_version": "baseline present but no version/release/checkpoint marker",
    "metric": "no metric fact extracted",
    "metric_statistics": "metrics/baselines present but no mean/std/significance marker",
    "limitation": "no limitation fact extracted",
    "conflict": "same canonical parameter + scope has >1 normalised value",
    "unreadable_pdf": "PDF source readable=false",
}


def _norm_text(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v)).strip().strip("\"'`").lower()


def _same_value(a: Any, b: Any) -> bool:
    na, nb = _norm_text(a), _norm_text(b)
    if na == nb:
        return True
    try:
        return float(na) == float(nb)
    except Exception:
        return False


def _path_value(obj: Any, path: str) -> Any:
    """Resolve $.a.b[0].c style paths. Return a sentinel on failure."""
    if path == "$":
        return obj
    body = path[1:] if path.startswith("$") else path
    cur = obj
    for m in re.finditer(r"\.([^.\[\]]+)|\[(\d+)\]", body):
        key, idx = m.group(1), m.group(2)
        if idx is not None:
            if not isinstance(cur, list) or int(idx) >= len(cur):
                return _MISSING
            cur = cur[int(idx)]
        else:
            if not isinstance(cur, dict) or key not in cur:
                return _MISSING
            cur = cur[key]
    return cur


_MISSING = object()


def _source_obj(text: str) -> Any:
    try:
        return json.loads(text)
    except Exception:
        pass
    if yaml is not None:
        try:
            return yaml.safe_load(text)
        except Exception:
            return _MISSING
    return _MISSING


def _has_code_version(ext: "Extraction") -> bool:
    """Detect an explicit code commit / release version, never infer one."""
    for f in ext.software:
        n = canon(f.get("name", ""))
        v = str(f.get("value", "")).strip().lower()
        if ("commit" in n or "git" in n or "code_version" in n or "revision" in n
                or re.fullmatch(r"[0-9a-f]{7,40}", v)):
            return True
    for c in ext.commands:
        v = str(c.get("value", "")).lower()
        if "git checkout" in v or "git rev-parse" in v or "git describe" in v:
            return True
    return False


def _has_data_access(ext: "Extraction") -> bool:
    """Detect a data acquisition route (URL/path/download/library)."""
    blob = " ".join(str(x.get("value", "")) + " " + str(x.get("quote", ""))
                    for x in (ext.datasets + ext.splits + ext.commands)).lower()
    return bool(re.search(r"https?://|download|wget|kaggle|torchvision|huggingface|"
                          r"\bpath\b|\bfile\b|获取|下载", blob))


def _has_repeats(ext: "Extraction") -> bool:
    return any(p.get("canonical") in {"repeats", "n_repeats", "runs", "num_seeds"}
               for p in ext.parameters)


def _has_baseline_protocol(ext: "Extraction") -> bool:
    blob = " ".join(str(x.get("value", "")) + " " + str(x.get("quote", ""))
                    for x in ext.baselines).lower()
    return bool(re.search(r"same budget|same data|same protocol|equal budget|identical|"
                          r"同预算|同数据|同协议", blob))


def _has_dataset_version(ext: "Extraction") -> bool:
    blob = " ".join(str(x.get("value", "")) + " " + str(x.get("quote", ""))
                    for x in ext.datasets).lower()
    return bool(re.search(r"\bversion\b|v\d+|版本", blob))


def _has_dataset_size_preprocess(ext: "Extraction") -> bool:
    blob = " ".join(str(x.get("value", "")) + " " + str(x.get("quote", ""))
                    for x in ext.datasets).lower()
    return bool(re.search(r"\b(size|samples|images|preprocess|resize|normal|augment|"
                          r"规模|预处理)\b", blob))


def _has_split_randomisation(ext: "Extraction") -> bool:
    blob = " ".join(str(x.get("value", "")) + " " + str(x.get("quote", ""))
                    for x in (ext.datasets + ext.splits)).lower()
    return bool(re.search(r"random|seed|stratif|shuffle|随机|分层", blob))


def _has_metric_statistics(ext: "Extraction") -> bool:
    blob = " ".join(str(x.get("value", "")) + " " + str(x.get("quote", ""))
                    for x in (ext.baselines + ext.metrics)).lower()
    return bool(re.search(r"mean|std|standard deviation|±|\+/-|p-value|p\s*<|t-test|ttest|"
                          r"significan|confidence interval|\bci\b|variance|方差|标准差|均值|显著", blob))


def _has_baseline_version(ext: "Extraction") -> bool:
    blob = " ".join(str(x.get("value", "")) + " " + str(x.get("quote", ""))
                    for x in ext.baselines).lower()
    return bool(re.search(r"\bversion\b|v\d+|版本|release|checkpoint", blob))


def _is_real_split(m, text: str) -> bool:
    raw = m.group(0)
    if re.match(r"^\s*\d{1,2}:\d{2}:\d{2}", text.strip()):
        return False
    low = text.lower()
    ctx = any(k in low for k in ("split", "ratio", "divided", "partition", "hold out",
                                 "hold-out", "train/val", "train / val", "划分", "比例", "训练/验证"))
    try:
        vals = [float(x) for x in m.groups() if x is not None]
    except Exception:
        vals = []
    looks_ratio = bool(vals) and (sum(vals) in (100.0, 1.0) or all(v <= 1.0 for v in vals))
    return ctx or looks_ratio


class Extractor:
    def __init__(self, sources: List[Source]):
        self.sources = sources
        self.facts: List[Fact] = []
        self._seen: set = set()
        self._counter = 0
        self.truncated = False
        self._explicit_steps: List[Dict[str, Any]] = []

    # -------------------------------------------------------------- primitives
    @staticmethod
    def _scope(target: str, quote: str, ftype: str) -> str:
        t = canon(target)
        q = str(quote).lower()
        if "baseline" in t or "baseline" in q:
            return "baseline"
        if any(k in t for k in ("eval", "test", "valid")) or any(
                k in q for k in ("test_", "val_", "validation", "eval", "评测", "测试")):
            return "test" if "test" in t else "eval"
        if any(k in t for k in ("data", "preprocess", "loader")):
            return "data"
        if "model" in t:
            return "model"
        return "train"

    def add(self, ftype: str, name: str, value: str, source: Source, locator: str,
            quote: str, unit: str = "", target: str = "", confidence: str = "high",
            status: str = "verified", notes: str = "") -> Optional[Fact]:
        value = str(value).strip().strip('"\'`')
        value = value.lstrip("=:").strip()
        value = re.sub(r"\s+", " ", value)
        if not value or value.lower() in {"none", "null", "n/a", "na", "-"}:
            return None
        if canon(name) in META_KEYS or _noise_name(name):
            return None
        if not _printable_value(value):
            return None
        if ftype in {"parameter", "seed"} and len(value) > 80:
            return None
        if ftype == "parameter" and len(value.split()) > 4:
            return None
        if len(self.facts) >= MAX_FACTS:
            self.truncated = True
            return None
        key = (ftype, canon(name), str(value).lower(), source.sid, locator)
        if key in self._seen:
            return None
        self._seen.add(key)
        self._counter += 1
        page = 1
        lm = re.match(r"L(\d+)$", str(locator))
        if lm:
            page = source.page_for_line(int(lm.group(1)))
        cname = canon(name)
        if ftype == "metric":
            cname = METRIC_ALIAS.get(cname, cname)
        f = Fact(fid=f"F{self._counter:03d}", type=ftype, name=name, value=value,
                 unit=unit, target=target, source_id=source.sid, locator=locator,
                 quote=re.sub(r"\s+", " ", quote).strip()[:240], confidence=confidence,
                 status=status, notes=notes, canonical=cname,
                 scope=self._scope(target, quote, ftype),
                 value_source_level=_source_level(source.kind, notes), page=page)
        self.facts.append(f)
        return f

    def _split_value_unit(self, value: str) -> Tuple[str, str]:
        v = str(value).strip()
        m = re.search(r"(\d[\w.%+\-]*)\s*([A-Za-z%/]+)\s*$", v)
        if m and UNIT_RE.match(" " + m.group(2)):
            return m.group(1), m.group(2)
        return v, ""

    # --------------------------------------------------------------- structured
    def flatten_structured(self, source: Source) -> None:
        obj = None
        txt = source.text.strip()
        if not txt:
            return
        if source.kind == "config":
            try:
                if source.path.lower().endswith((".yaml", ".yml")) and yaml is not None:
                    obj = yaml.safe_load(txt)
                else:
                    obj = json.loads(txt)
            except Exception:
                obj = None
        if obj is None:
            return
        self._walk_obj(obj, source, prefix="$")

    def _walk_obj(self, obj: Any, source: Source, prefix: str, target: str = "") -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                name = str(k)
                if canon(name) in META_KEYS:
                    continue
                path = f"{prefix}.{name}"
                tgt = target or prefix
                if isinstance(v, (dict, list)):
                    self._walk_obj(v, source, path, target=name if target == "" else target)
                    continue
                if isinstance(v, bool):
                    val = "true" if v else "false"
                elif v is None:
                    continue
                else:
                    val = str(v)
                ftype = classify_key(name)
                if ftype == "other" and NUM_RE.search(val):
                    ftype = "parameter"
                unit, val2 = "", val
                if ftype == "parameter":
                    val2, unit = self._split_value_unit(val)
                self.add(ftype, name, val2, source, path,
                         quote=f"{name}: {val}", unit=unit,
                         target="" if tgt == "$" else str(tgt).strip("$."))
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                if isinstance(v, (dict, list)):
                    self._walk_obj(v, source, f"{prefix}[{i}]", target=target)
                elif isinstance(v, str) and len(v.strip()) >= 8:
                    self._scan_sentence(v, source, f"{prefix}[{i}]", target)

    # ------------------------------------------------------------ line scanning
    def scan_lines(self, source: Source) -> None:
        if not source.readable or not source.text:
            return
        if source.kind in {"config"}:
            # structured pass already handled it; still parse if it failed
            parsed = False
            try:
                if source.path.lower().endswith((".yaml", ".yml")) and yaml is not None:
                    parsed = yaml.safe_load(source.text) is not None
                else:
                    parsed = json.loads(source.text) is not None
            except Exception:
                parsed = False
            if parsed:
                return
        # whole-file version markers (VERSION / COMMIT / git refs)
        fname = source.path.replace("\\", "/").split("/")[-1].lower()
        if fname in {"version", "commit", "revision", "git_hash", "head",
                     ".git_head", "git-commit", "commit_id"}:
            text = source.text.strip()
            vm = re.search(r"[0-9a-f]{7,40}|v?\d+\.\d+(?:\.\d+)?", text)
            if vm and len(text) < 400:
                self.add("software", "code_version", vm.group(0), source, "L1", text,
                         target="reproducibility", confidence="medium")
                return
        in_limitation_section = False
        in_step_section = False
        in_reference_section = False
        for idx, line in enumerate(source.lines(), 1):
            raw = line.rstrip("\n")
            stripped = raw.strip()
            if not stripped or len(stripped) > 2000:
                continue
            loc = f"L{idx}"
            # pinned dependency / container image lines (requirements/environment/Dockerfile)
            pm = re.match(r"^\s*[-*]?\s*([A-Za-z][\w.\-]*)\s*(?:={2}|>={1,2}|~=|<={1,2})\s*"
                          r"([\w.+\-]+)\s*$", stripped)
            if pm:
                self.add("software", pm.group(1), pm.group(2), source, loc, stripped,
                         target="environment")
                continue
            fm = re.match(r"^\s*FROM\s+(\S+)", stripped, re.I)
            if fm:
                self.add("software", "base_image", fm.group(1), source, loc, stripped,
                         target="environment")
                continue
            if stripped.startswith("#"):
                head = stripped.lower()
                in_reference_section = any(w in head for w in
                                           ("references", "bibliography", "参考文献", "引用文献"))
                in_limitation_section = any(w in head for w in
                                            ("limitation", "限制", "局限", "failure mode", "失效"))
                in_step_section = any(w in head for w in
                                      ("procedure", "workflow", "pipeline", "protocol",
                                       "steps", "step-by-step", "流程", "步骤", "实验过程"))
                continue
            if in_reference_section:
                continue
            if in_step_section and len(stripped) >= 8:
                sm = re.match(r"^\s*(?:step\s*\d+\s*[:.)\-]?|第\s*\d+\s*步\s*[:：]?|"
                              r"\d{1,2}\s*[.)、]|[-*+])\s*(.+)$", stripped, re.I)
                if sm:
                    stext = sm.group(1).strip()
                    if len(stext) >= 8 and len(self._explicit_steps) < 30:
                        self._explicit_steps.append({
                            "text": stext[:400], "source_id": source.sid,
                            "locator": loc, "quote": stripped[:400],
                        })
            if in_limitation_section and len(stripped) >= 15:
                clean = re.sub(r"^\s*(?:[-*+]|\d+\.)\s*", "", stripped).strip()
                if len(clean) >= 15:
                    self.add("limitation", "limitation", clean[:400], source, loc, stripped,
                             target="scope", confidence="medium")
            # commands
            low = stripped.lower()
            if any(low.startswith(c) for c in COMMAND_STARTS) or stripped.startswith("$"):
                cmd = stripped[2:].strip() if stripped.startswith("$ ") else stripped
                self.add("command", "command", cmd, source, loc, raw, target="run")
                self._scan_cli_args(cmd, source, loc)
                continue
            # timestamped log / key=value tokens
            for m in re.finditer(r"(?<![\w.])([A-Za-z_][\w.\-]{0,40})\s*=\s*([^\s,;]+)", stripped):
                k, v = m.group(1), m.group(2)
                ft = classify_key(k)
                if ft == "other" and not NUM_RE.search(v):
                    continue
                vv, unit = self._split_value_unit(v) if ft in {"parameter", "metric"} else (v, "")
                line_low = stripped.lower()
                tgt = "baseline" if "baseline" in line_low else (
                    "eval" if any(x in line_low for x in ("test_", "val_", "eval_", "validation")) else "")
                self.add(ft, k, vv, source, loc, m.group(0), unit=unit, target=tgt,
                         confidence="high" if ft != "other" else "medium")
            # key: value (avoid URL / time / plain prose)
            m = re.match(r"^[-*]?\s*([A-Za-z_][\w .\-/]{0,50}?)\s*[:：]\s*(.+)$", stripped)
            if m:
                _k = m.group(1).strip()
                # a capitalised multi-word key is prose ("Training used batch_size:"),
                # not a config key; let the sentence/NL scanner handle it
                if (len(_k.split()) >= 3 and _k[:1].isupper()) or len(_k.split()) > 4:
                    m = None
            if m and "http" not in stripped[:20]:
                k, v = m.group(1).strip(), m.group(2).strip()
                if len(v) <= 300 and not v.endswith(".") or NUM_RE.search(v):
                    ft = classify_key(k)
                    if ft != "other" or (NUM_RE.search(v) and len(v) < 60):
                        if ft == "dataset":
                            v = re.split(r"[,;，。]", v)[0].strip()
                            if not v or (not v[0].isupper() and not v[:1].isdigit()
                                         and canon(k) in {"dataset", "data", "corpus"}):
                                continue
                            if len(v) > 90:
                                continue
                            if ("split" in canon(k) or "ratio" in canon(k)) and len(v) > 40:
                                continue
                        if ft in {"parameter", "metric"}:
                            vv, unit = self._split_value_unit(v)
                        else:
                            vv, unit = v, ""
                        self.add(ft if ft != "other" else "parameter", k, vv, source, loc,
                                 stripped, unit=unit, target="")
            # sentences
            self._scan_sentence(raw, source, loc)

    def _scan_sentence(self, text: str, source: Source, loc: str, target: str = "") -> None:
        text = text.strip()
        if not text:
            return
        low = text.lower()
        clean = re.sub(r"^\s*(?:[-*+]|\d+\.)\s*", "", text).strip()
        clean = re.sub(r"^#+\s*", "", clean).strip()
        # limitations
        if (any(w in low for w in LIMIT_WORDS) and len(clean) >= 20
                and not text.lstrip().startswith("#")):
            self.add("limitation", "limitation", clean[:400], source, loc, text,
                     target=target or "scope", confidence="medium")
        # commands inside prose
        for m in re.finditer(r"(?:^|\s)((?:python3?|torchrun|accelerate launch|bash|sh|pip|conda|docker run|git clone)\s+[^.;\n]{3,200})", text):
            cmd = m.group(1).strip()
            self.add("command", "command", cmd, source, loc, text, target="run",
                     confidence="medium")
            self._scan_cli_args(cmd, source, loc)
        # seeds
        sm = re.search(r"(?:random\s+seed|seed|随机种子|种子)\s*(?:is|was|=|:|设为|为)?\s*(\d{1,8})", text, re.I)
        if sm:
            self.add("seed", "random seed", sm.group(1), source, loc, text, target="reproducibility")
        # software versions
        for pat, nm in [
            (r"\bpython\s*(?:==|>=|=|:)?\s*v?(\d+\.\d+(?:\.\d+)?)", "python"),
            (r"\b(?:torch|pytorch)\s*(?:==|>=|=|:)?\s*v?(\d+\.\d+(?:\.\d+)?)", "torch"),
            (r"\btensorflow\s*(?:==|>=|=|:)?\s*v?(\d+\.\d+(?:\.\d+)?)", "tensorflow"),
            (r"\bcuda\s*(?:==|>=|=|:)?\s*v?(\d+\.\d+(?:\.\d+)?)", "cuda"),
            (r"\bcudnn\s*(?:==|>=|=|:)?\s*v?(\d+(?:\.\d+)+)", "cudnn"),
        ]:
            mm = re.search(pat, text, re.I)
            if mm:
                self.add("software", nm, mm.group(1), source, loc, text, target="environment")
        # explicit code commit / release version (never guessed)
        for pat in (
            r"\bgit\s+commit\s*[:=]?\s*([0-9a-f]{7,40})",
            r"\bcommit\s*(?:hash|id|sha)?\s*[:=]\s*([0-9a-f]{7,40})",
            r"\b(?:code|repo|repository)\s*(?:version|release|tag)\s*[:=]\s*v?([\w.\-]+)",
            r"\brelease\s+v(\d+\.\d+(?:\.\d+)?)",
        ):
            cm = re.search(pat, text, re.I)
            if cm:
                self.add("software", "code_version", cm.group(1), source, loc, text,
                         target="reproducibility", confidence="medium")
                break
        # hardware
        gm = re.search(r"\b(\d{1,3})\s*(?:x\s*)?(?:NVIDIA\s+)?"
                       r"(A100|H100|H800|V100|P100|A800|T4|A40|L4|TPU)\s*(?:GPUs?|TPUs?|chips?)?",
                       text, re.I)
        if gm:
            self.add("hardware", "accelerator", f"{gm.group(1)} x {gm.group(2)}",
                     source, loc, text, target="compute", confidence="medium")
        om = re.search(r"\b(AdamW?|SGD|RMSprop|Adagrad)\b", text)
        if om:
            self.add("parameter", "optimizer", om.group(1), source, loc, text,
                     target="train", confidence="medium")
        hm = re.search(r"\b(?:(\d+)\s*[x×]\s*)?((?:NVIDIA\s+)?(?:A100|H100|H800|V100|A800|"
                       r"RTX\s*\d{4}|Tesla\s+\w+|P100|T4|A40|L4|TPU\s*v?\d+|CPU|AMD\s+\w+|EPYC\s+\w+))"
                       r"(?:\s*(?:SXM|PCIe|80GB|40GB|32GB|24GB|16GB))?", text, re.I)
        if hm:
            val = hm.group(0).strip()
            self.add("hardware", "accelerator", val, source, loc, text,
                     target="compute", confidence="medium")
        # named corpora / benchmarks mentioned in prose
        cm = re.search(r"\b([A-Z][A-Za-z0-9\-]*(?:Corpus|Dataset|Benchmark))\b", text)
        if cm:
            self.add("dataset", "dataset", cm.group(1), source, loc, text,
                     target="data", confidence="medium")
        for nm in re.findall(r"\b(English Wikipedia|BooksCorpus|SQuAD(?:\s*[12]\.[01])?|GLUE|CoNLL-2003|WMT\s*\d{4})\b", text):
            self.add("dataset", "dataset", nm, source, loc, text, target="data",
                     confidence="medium")
        # accelerator families commonly named in prose
        for pat, val in [(r"\b(?:Cloud\s+)?TPUs?\b", "TPU"),
                         (r"\bGPUs?\b", "GPU")]:
            if re.search(pat, text, re.I):
                self.add("hardware", "accelerator", val, source, loc, text,
                         target="compute", confidence="low")
        # baseline sentence
        if any(w in low for w in ("baseline", "compared with", "compared to", "control", "基线", "对照")):
            bm = re.search(r"(?:baseline|control|compared (?:with|to)|基线|对照(?:组)?)\s*[:：]?\s*"
                           r"([A-Za-z0-9][\w .+\-/()]{1,60})", text, re.I)
            if bm:
                self.add("baseline", "baseline", bm.group(1).strip(" .;,，。"), source, loc,
                         text, target="comparison", confidence="medium")
        # dataset version
        dm = re.search(r"(?:dataset|data set|数据集|corpus)\s*[:：=]\s*([A-Za-z0-9][\w .+\-]{0,48})", text, re.I)
        if dm:
            val = re.split(r"[,;，。]", dm.group(1))[0].strip(" .,;，。")
            if val and val[0].isupper() or val[:1].isdigit():
                self.add("dataset", "dataset", val, source, loc, text,
                         target="data", confidence="medium")
        # splits and ratios
        for m in SPLIT_RE.finditer(text):
            if _is_real_split(m, text):
                self.add("split", "split ratio", m.group(0).strip(), source, loc, text,
                         target="data partition", confidence="medium")
        # metrics
        for mk in METRIC_KEYS:
            mm = re.search(r"\b" + re.escape(mk) + r"\b\s*(?:=|:|of|为)?\s*([0-9]+(?:\.[0-9]+)?%?)",
                           text, re.I)
            if mm:
                self.add("metric", mk, mm.group(1), source, loc, text, target="evaluation",
                         confidence="medium")
                break
        # natural-language parameter mentions (papers/PDF prose)
        text_low = text.lower()
        per_epoch_log = ("train_loss" in text_low or "val_loss" in text_low
                         or "val_accuracy" in text_low
                         or re.search(r"epoch\s*[=:]\s*\d+\s*/", text_low) is not None)
        for pat, pname in NL_PARAM_PATTERNS:
            if pname == "epochs" and per_epoch_log:
                continue
            mm = re.search(pat, text, re.I)
            if mm:
                self.add("parameter", pname, mm.group(1), source, loc, text,
                         target="train", confidence="medium")
        # generic "name = number unit" within prose
        for m in re.finditer(r"\b([A-Za-z_][\w\-]{1,30})\s*=\s*([-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?)\s*([A-Za-z%]+)?", text):
            k, v, u = m.group(1), m.group(2), m.group(3) or ""
            if classify_key(k) != "other" and (not u or UNIT_RE.match(" " + u)):
                self.add(classify_key(k), k, v, source, loc, m.group(0), unit=u,
                         confidence="medium")

    def scan_code(self, source: Source) -> None:
        if source.kind != "code":
            return
        text = source.text
        for idx, line in enumerate(source.lines(), 1):
            m = re.search(r"add_argument\(\s*['\"]--?([\w\-]+)['\"]([^)]*?)\)", line)
            if m:
                name, rest = m.group(1), m.group(2)
                dm = re.search(r"default\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^,\)]+))", rest)
                if dm:
                    val = next((g for g in dm.groups() if g is not None), "").strip()
                    ft = classify_key(name)
                    if ft != "other" or NUM_RE.search(val):
                        self.add(ft if ft != "other" else "parameter", name, val, source,
                                 f"L{idx}", line, target="CLI default")
            m = re.match(r"^\s*([A-Za-z_]\w*)\s*=\s*([-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?)\s*$", line)
            if m:
                k, v = m.group(1), m.group(2)
                ft = classify_key(k)
                if ft != "other" or re.search(r"(seed|lr|batch|epoch|rate|size|len)", k, re.I):
                    self.add(ft if ft != "other" else "parameter", k, v, source, f"L{idx}", line,
                             target="code constant")
            if re.search(r"random\.seed|np\.random\.seed|torch\.manual_seed|set_seed", line):
                sm = re.search(r"(\d+)", line)
                if sm:
                    self.add("seed", "random seed", sm.group(1), source, f"L{idx}", line,
                             target="reproducibility")

    def scan_markdown_tables(self, source: Source) -> None:
        """Parse Markdown pipe tables (header | --- | rows) into facts."""
        if not source.readable or not source.text:
            return
        lines = source.lines()
        i = 0
        while i < len(lines) - 1:
            head = lines[i].strip()
            sep = lines[i + 1].strip()
            if "|" in head and re.match(r"^\|?[\s:|-]+\|?$", sep) and "-" in sep:
                headers = [h.strip() for h in head.strip("|").split("|")]
                hl = [canon(h) for h in headers]
                kv_table = (len(headers) >= 2 and hl[0] in
                            {"parameter", "name", "key", "hyperparameter", "setting", "参数", "名称"}
                            and hl[1] in {"value", "val", "取值", "值", "setting"})
                j = i + 2
                while j < len(lines) and lines[j].strip().startswith("|"):
                    cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                    if kv_table and len(cells) >= 2:
                        name, cell = cells[0], cells[1]
                        ft = classify_key(name)
                        if ft != "other" or NUM_RE.search(cell):
                            self.add(ft if ft != "other" else "parameter", name, cell,
                                     source, f"L{j + 1}", lines[j],
                                     target="markdown table", confidence="medium",
                                     notes="read from markdown table (key/value)")
                        j += 1
                        continue
                    for k, cell in enumerate(cells):
                        if k >= len(headers) or not headers[k] or not cell:
                            continue
                        name, ft = headers[k], classify_key(headers[k])
                        if ft == "other" and not NUM_RE.search(cell):
                            continue
                        self.add(ft if ft != "other" else "parameter", name, cell,
                                 source, f"L{j + 1}", lines[j],
                                 target="markdown table", confidence="medium",
                                 notes="read from markdown table")
                    j += 1
                i = j
            else:
                i += 1

    def _scan_cli_args(self, text: str, source: Source, loc: str) -> None:
        """Parse --name value / --name=value so run commands become provenance
        for the values actually used, and can conflict with config/code."""
        low = text.lower()
        tgt = "eval" if re.search(r"\b(eval|test|valid|evaluate)\b", low) else "train"
        for m in re.finditer(r"--([A-Za-z][\w\-]*)(?:\s+|=)(\"[^\"]*\"|'[^']*'|[^\s]+)", text):
            name, val = m.group(1), m.group(2).strip("\"'")
            if not val or val.startswith("-") and not NUM_RE.search(val):
                continue
            ft = classify_key(name)
            if ft not in {"parameter", "seed"}:
                continue
            vv, unit = self._split_value_unit(val) if ft == "parameter" else (val, "")
            self.add(ft, name, vv, source, loc, m.group(0), unit=unit, target=tgt,
                     confidence="high", notes="value read from run command")

    # --------------------------------------------------------------- tables
    def scan_tables(self, source: Source) -> None:
        rows = load_csv(source)
        if not rows:
            return
        header = [canon(c) for c in rows[0]]
        if not header:
            return
        for ridx, row in enumerate(rows[1:], 2):
            rec = {header[i] if i < len(header) else f"col{i}": v for i, v in enumerate(row)}
            first = " ".join(row[:2]).lower()
            if any(w in first for w in ("baseline", "基线", "control", "对照")):
                self.add("baseline", "baseline", " | ".join(row), source, f"R{ridx}",
                         " | ".join(row), target="comparison")
            for k, v in rec.items():
                ft = classify_key(k)
                if ft == "other":
                    continue
                self.add(ft, k, v, source, f"R{ridx}:{k}", " | ".join(row),
                         target="table")

    # ------------------------------------------------------------ provenance
    def _verify_provenance(self) -> Dict[str, Any]:
        """Re-check every fact against the source at its locator.

        Line facts must contain the value (or quote) at that line; structured
        facts are resolved through their JSON path; table facts are looked up in
        the CSV row. Anything not checkable is reported as unchecked, never as
        verified by default.
        """
        by_sid = {s.sid: s for s in self.sources}
        checked = verified = failed = unchecked = 0
        failures: List[Dict[str, Any]] = []
        for f in self.facts:
            src = by_sid.get(f.source_id)
            if src is None or not src.readable:
                f.verified = False
                f.verification = "unreadable_source"
                unchecked += 1
                continue
            loc = str(f.locator or "")
            ok: Optional[bool] = None
            if re.fullmatch(r"L\d+", loc):
                n = int(loc[1:])
                lines = src.lines()
                if 1 <= n <= len(lines):
                    line = lines[n - 1]
                    nl = _norm_text(line)
                    ok = (_norm_text(f.value) in nl) or (_norm_text(f.quote) in nl)
                else:
                    ok = False
            elif loc.startswith("$"):
                obj = _source_obj(src.text) if src.kind in {"config"} else _MISSING
                leaf = _path_value(obj, loc) if obj is not _MISSING else _MISSING
                if leaf is _MISSING:
                    # fall back to a text presence check, and say so
                    if _norm_text(f.value) in _norm_text(src.text):
                        f.verified = True
                        f.verification = "path_unresolved_value_present"
                        verified += 1
                        checked += 1
                    else:
                        ok = False
                else:
                    ok = _same_value(leaf, f.value)
            elif loc.startswith("R"):
                rows = load_csv(src)
                m = re.match(r"R(\d+)", loc)
                idx = int(m.group(1)) - 1 if m else -1
                row = rows[idx] if 0 <= idx < len(rows) else None
                ok = bool(row) and any(_same_value(f.value, c) for c in row)
            if ok is None:
                f.verification = "unchecked_locator"
                unchecked += 1
            elif ok:
                f.verified = True
                f.verification = f.verification if f.verification.startswith("path_unresolved") else "verified"
                verified += 1
                checked += 1
            else:
                f.verified = False
                f.verification = "value_not_found_at_locator"
                failed += 1
                checked += 1
                if len(failures) < 20:
                    failures.append({"fid": f.fid, "type": f.type, "name": f.name,
                                     "value": f.value, "source": f.source_id,
                                     "locator": f.locator})
        total = len(self.facts)
        return {
            "facts": total,
            "checked": checked,
            "verified": verified,
            "failed": failed,
            "unchecked": unchecked,
            "verification_rate": round(verified / total, 3) if total else 0.0,
            "failures": failures,
        }

    # ------------------------------------------------------------------ run
    def run(self) -> Extraction:
        ext = Extraction()
        for src in self.sources:
            if src.role == "task":
                continue
            if not src.readable:
                continue
            try:
                if src.kind == "config":
                    self.flatten_structured(src)
                if src.kind == "table":
                    self.scan_tables(src)
                if src.kind in {"doc", "text"}:
                    self.scan_markdown_tables(src)
                if src.kind == "code":
                    self.scan_code(src)
                self.scan_lines(src)
            except Exception as exc:  # never let one bad file kill the run
                ext.warnings.append(f"{src.path}: extraction error {exc}")
        ext.facts = list(self.facts)
        ext.provenance_check = self._verify_provenance()
        if self.truncated:
            ext.warnings.append(f"fact extraction capped at {MAX_FACTS} records; remaining material not indexed")
        self._dedupe_and_route(ext)
        self._detect_conflicts(ext)
        self._build_steps(ext)
        self._find_gaps(ext)
        return ext

    # ------------------------------------------------------------- routing
    def _dedupe_and_route(self, ext: Extraction) -> None:
        # collapse repeated sentence-level limitations
        seen_lim = set()
        for f in self.facts:
            d = f.public()
            if f.type == "parameter":
                ext.parameters.append(d)
            elif f.type == "dataset":
                if canon(f.name) in {"split", "splits", "train_split", "val_split",
                                      "valid_split", "test_split"}:
                    ext.splits.append(d)
                elif canon(f.name) in {"train_ratio", "val_ratio", "valid_ratio", "test_ratio"}:
                    ext.splits.append(d)
                else:
                    ext.datasets.append(d)
            elif f.type == "split":
                ext.splits.append(d)
            elif f.type == "hardware":
                ext.hardware.append(d)
            elif f.type == "software":
                ext.software.append(d)
            elif f.type == "seed":
                ext.seeds.append(d)
            elif f.type == "baseline":
                ext.baselines.append(d)
            elif f.type == "metric":
                ext.metrics.append(d)
            elif f.type == "command":
                ext.commands.append(d)
            elif f.type == "limitation":
                k = canon(f.value)[:120]
                if k not in seen_lim:
                    seen_lim.add(k)
                    ext.limitations.append(d)

    # ------------------------------------------------------------ conflicts
    def _norm_val(self, v: str) -> str:
        v = str(v).strip().lower().replace(",", "")
        try:
            return f"{float(v):.10g}"
        except Exception:
            return v

    def _detect_conflicts(self, ext: Extraction) -> None:
        groups: Dict[str, List[Dict[str, Any]]] = {}
        for p in ext.parameters:
            key = f"{p['canonical']}::{p.get('scope') or 'train'}"
            groups.setdefault(key, []).append(p)
        for name, items in groups.items():
            vals = {self._norm_val(i["value"]) for i in items}
            if len(vals) > 1:
                base, _, scope = name.partition("::")
                conf = {
                    "type": "parameter_conflict",
                    "parameter": name,
                    "display_name": human(base) + (f"（{scope}）" if scope not in {"train", ""} else ""),
                    "candidates": [
                        {"value": i["value"], "unit": i["unit"], "source": i["source_id"],
                         "locator": i["locator"], "quote": i["quote"],
                         "source_kind": self._kind(i["source_id"])}
                        for i in items
                    ],
                }
                # prefer config-kind source as the manuscript default
                preferred = next((c for c in conf["candidates"]
                                  if c["source_kind"] == "config"), conf["candidates"][0])
                conf["preferred"] = preferred
                conf["note"] = "Values disagree across sources; the config value is shown in the manuscript and the discrepancy is flagged for author confirmation."
                ext.conflicts.append(conf)
                for i in items:
                    i["status"] = "conflict"
                    i["notes"] = (i.get("notes", "") + " conflicts with other sources").strip()

    def _kind(self, sid: str) -> str:
        for s in self.sources:
            if s.sid == sid:
                return s.kind
        return "unknown"

    # --------------------------------------------------------------- steps
    def _build_steps(self, ext: Extraction) -> None:
        def first(items):
            return items[0] if items else None
        def val(f):
            if not f:
                return ""
            return str(f.get("value", "")) + ((" " + str(f["unit"])) if f.get("unit") else "")
        def missing(text="材料未显式给出，待作者确认"):
            return text
        if self._explicit_steps:
            for i, st in enumerate(self._explicit_steps, 1):
                ext.steps.append({"order": i, "phase": "explicit", "text": st["text"],
                                  "input": "", "operation": st["text"], "output": "",
                                  "decision": "", "source_id": st["source_id"],
                                  "locator": st["locator"], "derived": False})
            for c in ext.commands[:8]:
                ext.steps.append({"order": len(ext.steps) + 1, "phase": "command",
                                  "text": c["value"], "input": "", "operation": c["value"],
                                  "output": "命令输出", "decision": "",
                                  "source_id": c["source_id"], "locator": c["locator"],
                                  "derived": False})
            return
        if ext.datasets or ext.splits:
            ds = first(ext.datasets)
            sp = first(ext.splits)
            f = ds or sp
            inp = (human(ds.get("name", "")) + "=" + val(ds)) if ds else missing("数据集未给出，待确认")
            if ext.splits:
                parts = []
                for x in ext.splits[:3]:
                    parts.append(human(x.get("name", "")) + "=" + val(x))
                decision = "; ".join(dict.fromkeys(parts))
            else:
                decision = missing("划分方式未给出，待确认")
            ext.steps.append({"order": 1, "phase": "data_preparation",
                              "text": "准备并划分数据集",
                              "input": f"数据集：{inp}", "operation": "按材料给出的预处理与划分说明加载并划分数据",
                              "output": "训练/验证/测试子集（子集用途见材料）",
                              "decision": f"划分比例/方式：{decision}",
                              "source_id": f["source_id"], "locator": f["locator"], "derived": True})
        if ext.software or ext.hardware:
            f = first(ext.software) or first(ext.hardware)
            hw = "、".join(human(x.get("name", "")) + "=" + val(x) for x in ext.hardware[:2]) or missing("硬件未给出，待确认")
            sw = "、".join(human(x.get("name", "")) + "=" + val(x) for x in ext.software[:2]) or missing("软件版本未给出，待确认")
            ext.steps.append({"order": 2, "phase": "environment_setup",
                              "text": "配置运行环境与计算资源",
                              "input": f"硬件：{hw}；软件：{sw}", "operation": "安装依赖并配置运行环境",
                              "output": "可运行的训练/评测环境",
                              "decision": "版本以材料所列版本为准，缺项待确认",
                              "source_id": f["source_id"], "locator": f["locator"], "derived": True})
        if ext.parameters:
            core = [p for p in ext.parameters if p.get("canonical") in
                    {"learning_rate", "batch_size", "epochs", "optimizer", "weight_decay"}]
            f = (core or ext.parameters)[0]
            ext.steps.append({"order": 3, "phase": "train",
                              "text": "按参数表配置并运行训练",
                              "input": "训练集 + 参数表（见 3.5）", "operation": "按参数表设置超参数并运行训练命令",
                              "output": "训练完成的模型/检查点（路径材料未给出则待确认）",
                              "decision": "轮数、早停等由材料参数决定；未给出则待确认",
                              "source_id": f["source_id"], "locator": f["locator"], "derived": True})
        if ext.metrics or ext.baselines:
            f = first(ext.baselines) or first(ext.metrics)
            ext.steps.append({"order": 4, "phase": "evaluation",
                              "text": "在测试集上评测并与基线比较",
                              "input": "测试集 + 训练得到的检查点", "operation": "运行评测命令并与基线对比",
                              "output": "评价指标结果",
                              "decision": "指标定义见 3.6；统计方式未给出则待确认",
                              "source_id": f["source_id"], "locator": f["locator"], "derived": True})
        for c in ext.commands[:8]:
            ext.steps.append({"order": len(ext.steps) + 1, "phase": "command",
                              "text": c["value"], "input": "", "operation": c["value"],
                              "output": "命令输出", "decision": "",
                              "source_id": c["source_id"], "locator": c["locator"], "derived": False})

    # ----------------------------------------------------------------- gaps
    def _find_gaps(self, ext: Extraction) -> None:
        def gap(category, question, severity="medium", evidence="", element="", rule=""):
            ext.gaps.append({"category": category, "question": question,
                             "severity": severity, "evidence": evidence,
                             "element": element or _GAP_ELEMENT.get(category, ""),
                             "rule": rule or _GAP_RULES.get(category, ""),
                             "requires_author_confirmation": True})
        if not ext.datasets:
            gap("dataset", "材料的名称、版本与规模未给出，请作者补充数据集标识（名称+版本）。",
                "high", rule="no dataset fact extracted")
        else:
            if not _has_dataset_version(ext):
                gap("dataset_version", "数据集名称已给出，但版本未给出；请作者补充版本以避免复现歧义。",
                    "high", rule="dataset present but no version marker")
            if not _has_dataset_size_preprocess(ext):
                gap("dataset_size_preprocess", "数据集规模或预处理未给出；请作者补充样本量与预处理步骤。",
                    "medium", rule="dataset present but no size/preprocess marker")
        if not ext.splits:
            gap("dataset_split", "训练/验证/测试的划分比例与随机方式未给出，请作者补充划分方法。",
                "high", rule="no split fact extracted")
        elif not _has_split_randomisation(ext):
            gap("split_randomisation", "划分比例已给出，但未说明随机方式（随机/分层/固定种子），请作者补充。",
                "medium", rule="split present but no random/seed/stratif marker")
        if not _has_data_access(ext):
            gap("data_access", "未找到数据获取方式（下载地址、库/路径或访问条件），请作者补充以便复现。",
                "medium", rule="no URL/download/path/library marker in dataset/command facts")
        if not ext.hardware:
            gap("hardware", "未找到硬件信息（GPU/CPU 型号、数量、显存），请作者确认。",
                "medium", rule="no hardware fact extracted")
        if not ext.software:
            gap("software", "未找到软件版本（Python/PyTorch/CUDA 等），请作者补充环境版本。",
                "high", rule="no software fact extracted")
        if not ext.seeds:
            gap("seed", "未找到随机种子，请作者补充以保证可复现。",
                "high", rule="no seed fact extracted")
        if not _has_repeats(ext):
            gap("repeats", "未找到重复次数（独立运行/随机种子数量），请作者说明报告的是单次还是均值。",
                "medium", rule="no repeats/runs parameter extracted")
        if not ext.commands:
            gap("reproducibility", "未找到可执行的训练/评测命令，请作者提供复现命令。",
                "medium", rule="no command fact extracted")
        if not _has_code_version(ext):
            gap("code_version", "未找到代码提交/版本（commit、tag 或 release），请作者补充复现所需代码版本。",
                "medium", rule="no explicit commit/tag/release marker")
        if not ext.baselines:
            gap("baseline", "未找到基线对象及其版本，比较结论的可比性无法核验。",
                "medium", rule="no baseline fact extracted")
        else:
            if not _has_baseline_version(ext):
                gap("baseline_version", "基线对象已给出，但未给出其版本/来源，请作者补充以便比较可复核。",
                    "medium", rule="baseline present but no version/release/checkpoint marker")
            if not _has_baseline_protocol(ext):
                gap("baseline_protocol", "基线已给出，但未说明是否与本文方法同预算/同数据/同评测协议；请作者确认对照是否可比。",
                    "medium", rule="baseline present but no same-budget/data/protocol marker")
        if not ext.metrics:
            gap("metric", "未找到评价指标与统计方式，请作者补充。",
                "medium", rule="no metric fact extracted")
        elif not _has_metric_statistics(ext):
            gap("metric_statistics", "指标已给出，但未说明聚合与统计方式（均值/标准差/显著性检验/置信区间），请作者补充。",
                "medium", rule="metrics/baselines present but no mean/std/significance marker")
        if not ext.limitations:
            gap("limitation", "材料未显式给出限制条件；请作者指出具体失效场景与适用范围。",
                "medium", rule="no limitation fact extracted")
        for c in ext.conflicts:
            gap("conflict", f"参数 `{c['display_name']}` 在不同来源中取值不一致，需作者裁定。", "high",
                evidence="; ".join(f"{x['source']}:{x['locator']}={x['value']}"
                                   for x in c["candidates"]),
                rule="same canonical parameter + scope has >1 normalised value")
        for s in self.sources:
            if s.kind == "pdf" and not s.readable:
                gap("unreadable_pdf", f"PDF `{s.path}` 无可提取文本层（疑似扫描件），需 OCR 或人工录入。",
                    "high", evidence=s.error, rule="PDF source readable=false")
        # validation: drop exact duplicates, keep stable order
        seen = set()
        uniq = []
        for g in ext.gaps:
            key = (g["category"], g["question"])
            if key in seen:
                continue
            seen.add(key)
            uniq.append(g)
        ext.gaps = uniq


def extract(sources: List[Source]) -> Extraction:
    return Extractor(sources).run()
