"""Self-contained, responsive EN/VI public homepage; never queries GPUs or secrets."""
from __future__ import annotations

from html import escape
from string import Template

PROJECT_URL = "https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference"

COPY = {
    "en": {
        "nav_arch": "Architecture", "nav_models": "Models", "nav_flow": "Workflow",
        "nav_docs": "API reference", "lang_switch": "Tiếng Việt", "eyebrow": "SELF-HOSTED · TEXT & REASONING API",
        "hero_1": "Language model inference.", "hero_2": "Your infrastructure, your control.",
        "intro": "A CPU-first gateway for model-independent text inference. Authentication, scoped jobs and durable metadata are designed to keep inference separate from application data.",
        "cta_main": "Explore API contract", "cta_second": "View source repository",
        "mode_label": "Default runtime", "mode_value": "CPU MOCK",
        "mode_note": "Mock mode returns synthetic results. Model-specific modes run on L40S in private deployments.",
        "architecture_label": "01 / DESIGN", "architecture": "Separation by default.",
        "arch_intro": "Read-only routes serve CPU metadata. Private deployments use a dedicated GPU worker for each enabled model.",
        "client": "Trusted client", "client_note": "Rails / notebooks / server to server",
        "gateway": "CPU gateway", "gateway_note": "Auth · strict input · quota · model registry",
        "store": "Job store", "store_note": "Owner isolation · idempotency · recovery",
        "worker_step": "04 · OPT-IN", "worker": "GPU workers", "worker_note": "Private deployment · separate per model",
        "models_label": "02 / MODEL REGISTRY", "models": "Three primary models. One API contract.",
        "models_intro": (
            "The badges show the project's private deployment results. "
            "GPU readiness is specific to each deployment. The gateway defaults to CPU mock."
        ),
        "model_status": "Private L40S E2E recorded", "context": "Planned context", "flow_label": "03 / HTTP CONTRACT",
        "flow": "Observe, submit, recover.", "flow_intro": "Public metadata requires no token. Private operations require a Bearer token and return only owner-scoped results.",
        "public": "Public · no GPU calls", "private": "Bearer required", "recovery": "Owner-scoped recovery",
        "sample_label": "04 / GETTING STARTED", "sample": "Safe by design.",
        "sample_intro": "Local CPU smoke test. This read-only request does not verify model readiness or schedule inference.",
        "disclaimer": "This is a reference implementation for self-hosted operation, not a public inference service or a managed multi-tenant product.",
        "docs_more": "Read deployment and token rotation instructions in the repository.",
        "footer": "No external assets, analytics, script runtime or credentials on this page.",
    },
    "vi": {
        "nav_arch": "Kiến trúc", "nav_models": "Mô hình", "nav_flow": "Quy trình",
        "nav_docs": "Tài liệu API", "lang_switch": "English", "eyebrow": "TỰ TRIỂN KHAI · API VĂN BẢN & SUY LUẬN",
        "hero_1": "Suy luận với nhiều mô hình ngôn ngữ.", "hero_2": "Hạ tầng riêng, toàn quyền kiểm soát.",
        "intro": "CPU gateway cho suy luận văn bản độc lập với từng model. Xác thực, job theo client và metadata bền vững giúp tách dịch vụ suy luận khỏi dữ liệu ứng dụng.",
        "cta_main": "Xem hợp đồng API", "cta_second": "Xem mã nguồn",
        "mode_label": "Chế độ mặc định", "mode_value": "MÔ PHỎNG CPU",
        "mode_note": "Mode mock trả kết quả giả lập. Các mode theo model chạy trên L40S trong môi trường riêng.",
        "architecture_label": "01 / THIẾT KẾ", "architecture": "Phân tách ngay từ đầu.",
        "arch_intro": "Route chỉ đọc trả metadata trên CPU. Triển khai riêng dùng một GPU worker theo model và cần bật chủ động.",
        "client": "Ứng dụng tin cậy", "client_note": "Rails / notebook / server đến server",
        "gateway": "CPU gateway", "gateway_note": "Xác thực · kiểm tra dữ liệu · quota · registry",
        "store": "Kho lưu job", "store_note": "Cách ly client · chống trùng · phục hồi",
        "worker_step": "04 · BẬT CHỦ ĐỘNG", "worker": "GPU worker", "worker_note": "Triển khai riêng · mỗi model một worker",
        "models_label": "02 / DANH SÁCH MODEL", "models": "Ba model chính. Một hợp đồng API.",
        "models_intro": (
            "Các nhãn ghi kết quả nghiệm thu GPU của dự án. "
            "Mức độ sẵn sàng GPU phụ thuộc vào từng bản triển khai. Gateway mặc định dùng CPU mock."
        ),
        "model_status": "Đã ghi nhận E2E L40S trong môi trường triển khai riêng", "context": "Context dự kiến", "flow_label": "03 / HỢP ĐỒNG HTTP",
        "flow": "Xem trạng thái, gửi job, phục hồi.", "flow_intro": "Metadata công khai không cần token. Các thao tác riêng tư yêu cầu Bearer token và chỉ trả job thuộc client tương ứng.",
        "public": "Công khai · không chạy GPU", "private": "Yêu cầu Bearer", "recovery": "Phục hồi theo client",
        "sample_label": "04 / BẮT ĐẦU", "sample": "An toàn từ thiết kế.",
        "sample_intro": "Kiểm tra CPU gateway ở môi trường local. GET chỉ đọc này không xác minh model đã sẵn sàng và không lập lịch inference.",
        "disclaimer": "Đây là mã nguồn tham khảo để tự triển khai, không phải dịch vụ inference công khai hoặc hệ thống đa người dùng quản lý sẵn.",
        "docs_more": "Đọc hướng dẫn triển khai và thay token trong repository.",
        "footer": "Trang không tải tài nguyên ngoài, không dùng analytics, JavaScript hoặc credential.",
    },
}

PAGE = Template(r'''<!doctype html>
<html lang="$lang"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark"><meta name="description" content="$meta">
<title>Multi-Model LLM Text AI Inference · API</title>
<style>
:root{--bg:#070e1b;--surface:#0e1b2e;--surface2:#12243b;--border:#28415d;--text:#f0f6ff;--muted:#a4b7cf;--cyan:#63d8e5;--blue:#92b6ff;--amber:#f5ce8c}*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;color:var(--text);background:radial-gradient(ellipse 950px 430px at 75% 5%,#123458 0,transparent 76%),var(--bg);font:15px/1.65 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}a{color:inherit;text-decoration:none}a:focus-visible{outline:3px solid var(--cyan);outline-offset:4px;border-radius:4px}.shell{width:min(1140px,100% - 40px);margin:auto}.top{border-bottom:1px solid #24364a;background:#081322bd}.nav{min-height:76px;display:flex;align-items:center;gap:24px;justify-content:space-between;flex-wrap:wrap}.brand{display:flex;align-items:center;gap:10px;font-weight:750;letter-spacing:-.025em;font-size:16px}.mark{width:32px;height:32px;border-radius:10px;background:linear-gradient(145deg,var(--cyan),#547dff);display:grid;place-items:center;color:#081322;font-weight:900}.navlinks{display:flex;flex-wrap:wrap;gap:clamp(10px,2vw,26px);align-items:center}.navlinks a{font-size:13px;color:#c4d6eb}.navlinks a:hover,.footer a:hover{color:var(--cyan)}.navlinks .language{border:1px solid #47607a;border-radius:999px;padding:6px 13px;color:#fff}.hero{padding:104px 0 76px;max-width:980px}.eyebrow{font-size:11px;letter-spacing:.17em;text-transform:uppercase;font-weight:800;color:var(--cyan)}h1{font-size:clamp(36px,5.8vw,72px);line-height:1.09;letter-spacing:-.055em;max-width:980px;margin:22px 0 26px}h1 span{display:block;color:#96c4ff}.lede{max-width:790px;color:var(--muted);font-size:clamp(16px,1.7vw,19px);line-height:1.75;margin:0}.buttons{display:flex;gap:14px;flex-wrap:wrap;margin:30px 0}.button{display:inline-block;border-radius:11px;padding:12px 19px;font-size:14px;font-weight:700;border:1px solid #526b8b}.button.main{background:#a5e9fa;color:#092138;border-color:#a5e9fa}.button:hover{filter:brightness(1.12)}.notice{max-width:830px;display:flex;gap:16px;align-items:flex-start;border:1px solid #6e5b32;border-radius:14px;background:#2e271b9e;padding:17px 19px;color:#f3d9a8}.notice strong{display:block;font-size:12px;color:var(--amber);letter-spacing:.1em}.notice p{margin:3px 0 0;font-size:13px}.dot{width:9px;height:9px;flex:none;margin-top:7px;border-radius:99px;background:var(--amber)}section{padding:64px 0;border-top:1px solid #1e3249;scroll-margin-top:25px}.kicker{color:var(--cyan);font-size:11px;font-weight:800;letter-spacing:.18em}.sectiontitle{font-size:clamp(28px,3.5vw,44px);line-height:1.15;letter-spacing:-.04em;margin:9px 0 14px}.sub{color:var(--muted);font-size:15px;max-width:790px;margin-bottom:28px}.arch{display:grid;grid-template-columns:1fr 1fr;gap:14px}.node{border:1px solid var(--border);background:linear-gradient(160deg,#11243c,#0c192b);border-radius:16px;padding:24px;min-height:130px}.node .nr{font-size:11px;color:var(--cyan);font-weight:700;letter-spacing:.08em}.node h3{font-size:19px;margin:9px 0 5px}.node p{color:var(--muted);font-size:13px;margin:0}.node.disabled{border-style:dashed;opacity:.72}.models{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.model{border:1px solid var(--border);border-radius:16px;background:var(--surface);padding:22px;min-width:0}.status{font-size:11px;font-weight:800;color:var(--amber);padding:4px 8px;border:1px solid #846737;border-radius:999px;display:inline-block}.model h3{font-size:19px;line-height:1.35;overflow-wrap:anywhere}.model code{color:#d5e9ff;font-size:12px}.model p{margin:16px 0 0;color:var(--muted);font-size:13px}.flow{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.step{padding:20px;border-radius:15px;border:1px solid #2d4662;background:#0b1a2e}.step h3{font-size:14px;color:var(--cyan);margin:0 0 9px}.step code{font-size:12px;overflow-wrap:anywhere;color:#fff}.sample{border:1px solid var(--border);border-radius:16px;background:#081321;padding:22px;overflow-x:auto}pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.8;color:#b8e5e9;font:13px/1.8 ui-monospace,SFMono-Regular,Consolas,monospace}.fine{font-size:13px;color:var(--muted);margin-top:18px}.footer{border-top:1px solid #22364c;padding:25px 0 40px;color:var(--muted);font-size:13px}.footerinner{display:flex;justify-content:space-between;gap:25px;flex-wrap:wrap}@media(max-width:750px){.nav{padding:18px 0}.navlinks{width:100%;gap:12px 20px}.hero{padding:65px 0 55px}.arch,.models,.flow{grid-template-columns:1fr}section{padding:48px 0}.shell{width:min(1140px,100% - 30px)}.model h3{margin-bottom:8px}}@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
</style></head><body>
<header class="top"><nav class="nav shell" aria-label="Main navigation"><a class="brand" href="/"><span class="mark">M</span><span>LLM Text AI Inference</span></a><div class="navlinks"><a href="#architecture">$nav_arch</a><a href="#models">$nav_models</a><a href="#workflow">$nav_flow</a><a href="/docs/api">$nav_docs</a><a class="language" hreflang="$switch" href="/?lang=$switch">$lang_switch</a></div></nav></header>
<main class="shell"><div class="hero"><div class="eyebrow">$eyebrow</div><h1>$hero_1<span>$hero_2</span></h1><p class="lede">$intro</p>
<div class="buttons"><a class="button main" href="/docs/api">$cta_main</a><a class="button" href="$project_url" rel="noopener noreferrer">$cta_second</a></div>
<div class="notice" role="note"><div class="dot"></div><div><strong>$mode_label · $mode_value</strong><p>$mode_note</p></div></div></div>
<section id="architecture"><div class="kicker">$architecture_label</div><h2 class="sectiontitle">$architecture</h2><p class="sub">$arch_intro</p>
<div class="arch"><div class="node"><span class="nr">01 · HTTPS CLIENT</span><h3>$client</h3><p>$client_note</p></div><div class="node"><span class="nr">02 · FASTAPI</span><h3>$gateway</h3><p>$gateway_note</p></div><div class="node"><span class="nr">03 · POSTGRESQL / SQLITE LOCAL</span><h3>$store</h3><p>$store_note</p></div><div class="node disabled"><span class="nr">$worker_step</span><h3>$worker</h3><p>$worker_note</p></div></div></section>
<section id="models"><div class="kicker">$models_label</div><h2 class="sectiontitle">$models</h2><p class="sub">$models_intro</p>
<div class="models"><div class="model"><span class="status">$model_status</span><h3>Qwen3.8-Flash-Next</h3><code>qwen3p8_flash_next · UD-IQ4_XS</code><p>$context · 8192 tokens</p></div><div class="model"><span class="status">$model_status</span><h3>Ornith-1.5-35B-A3B</h3><code>ornith_1_5_35b_a3b · Q6_K</code><p>$context · 8192 tokens</p></div><div class="model"><span class="status">$model_status</span><h3>Nanbeige4.3-33B</h3><code>nanbeige4_3_33b · Q6_K</code><p>$context · 8192 tokens</p></div></div></section>
<section id="workflow"><div class="kicker">$flow_label</div><h2 class="sectiontitle">$flow</h2><p class="sub">$flow_intro</p>
<div class="flow"><div class="step"><h3>01 · $public</h3><code>GET /health<br>GET /v1/models</code></div><div class="step"><h3>02 · $private</h3><code>POST /v1/jobs/generations<br>POST /v1/jobs/benchmarks</code></div><div class="step"><h3>03 · $recovery</h3><code>GET /v1/jobs/{job_id}<br>GET /v1/jobs/by-request/{request_id}</code></div></div></section>
<section id="getting-started"><div class="kicker">$sample_label</div><h2 class="sectiontitle">$sample</h2><p class="sub">$sample_intro</p>
<div class="sample"><pre>curl --fail-with-body http://127.0.0.1:8000/health
curl --fail-with-body http://127.0.0.1:8000/v1/models</pre></div>
<p class="fine">$docs_more</p><p class="fine">$disclaimer</p></section></main>
<footer class="footer"><div class="shell footerinner"><span>© 2026 · Multi-Model LLM Text AI Inference</span><span>$footer</span></div></footer></body></html>''')


def render_landing(language: str = "en") -> str:
    language = language if language in COPY else "en"
    copy = {name: escape(value, quote=True) for name, value in COPY[language].items()}
    return PAGE.substitute(lang=language, switch="en" if language == "vi" else "vi",
                           meta=copy["intro"], project_url=escape(PROJECT_URL, quote=True), **copy)
