# Inline HTML/CSS template intentionally contains long presentation rules.
# ruff: noqa: E501

"""Static bilingual public landing page; no GPU calls, secrets or remote assets."""
from __future__ import annotations

from html import escape
from string import Template

PROJECT_URL = "https://github.com/dangkhoa2016/Multi-Model-LLM-Text-AI-Inference"

COPY = {'en': {'switch_other': 'Tiếng Việt',
        'nav_source': 'Source code',
        'nav_guide': 'API reference',
        'health_link': 'Health',
        'nav_label': 'Main navigation',
        'eyebrow': 'SELF-HOSTED · TEXT & REASONING API',
        'headline_top': 'Four language models.',
        'headline_bottom': 'One inference gateway.',
        'intro': 'Integrate text generation and multi-turn conversations through an authenticated, '
                 'OpenAI-compatible API, with durable asynchronous jobs and independently configured '
                 'GPU workers.',
        'primary': 'Explore API reference',
        'secondary': 'Getting started',
        'notice': 'Self-hosted developer API, not a public inference service. Local CPU mock returns '
                  'synthetic results; canonical modal mode uses enabled private GPU workers. Job '
                  'operations require Bearer authentication.',
        'diagram_label': 'ARCHITECTURE',
        'flow_client': 'Your application',
        'flow_gateway': 'CPU API gateway',
        'flow_workers': 'On-demand GPU inference',
        'store_role': 'Durable jobs',
        'security_role': 'Rate limit · lockout',
        'terminal_title': 'API OVERVIEW',
        'public_label': 'public',
        'terminal_detail': 'Public metadata does not activate GPUs or verify GPU readiness. '
                           'Authenticated jobs return only owner-scoped results. Local mock uses '
                           'SQLite by default.',
        'model_heading': 'Four models. One consistent API.',
        'model_desc': 'Each enabled GPU profile has independently pinned GGUF weights. Compare '
                      'responses using individual generation jobs; the benchmark endpoint is CPU mock '
                      'only. The mock catalog has three IDs; GPU readiness depends on deployment.',
        'model_label': 'MODEL',
        'qwen_note': 'UD-IQ4_XS · Strata · dedicated GPU worker (L40S reference)',
        'ornith_note': 'Q8_0 · llama.cpp · dedicated GPU worker (L40S reference)',
        'nanbeige_note': 'Q8_0 · llama.cpp · dedicated GPU worker (L40S reference)',
        'muse_note': 'Q8_0 · llama.cpp · dedicated GPU worker (L40S reference)',
        'steps_heading': 'Start building',
        'steps_desc': 'Deploy the gateway, connect your client and generate text with asynchronous '
                      'jobs or Chat Completions.',
        'step1': 'Configure your gateway',
        'step1_body': 'Configure Modal, PostgreSQL, Redis, private Secrets and verified GGUF Volumes. '
                      'Start locally with the CPU mock.',
        'step2': 'Connect securely',
        'step2_body': 'Read GET /health and GET /v1/models without a token. Authenticate generation '
                      'and job retrieval using your own Bearer token.',
        'step3': 'Handle async jobs',
        'step3_body': 'Submit a generation, poll GET /v1/jobs/{job_id} and recover using GET '
                      '/v1/jobs/by-request/{request_id}. Supply conversation history for multi-turn '
                      'requests.',
        'deployment_link': 'Deployment guide',
        'client_link': 'API reference',
        'async_link': 'Operations guide',
        'footer_note': 'Project source code is MIT licensed. Model weights and dependencies have their '
                       'own licenses.',
        'footer_links': 'Usage policy'},
 'vi': {'switch_other': 'English',
        'nav_source': 'Mã nguồn',
        'nav_guide': 'Tài liệu API',
        'health_link': 'Trạng thái',
        'nav_label': 'Điều hướng chính',
        'eyebrow': 'TỰ TRIỂN KHAI · API VĂN BẢN & SUY LUẬN',
        'headline_top': 'Bốn mô hình ngôn ngữ.',
        'headline_bottom': 'Một cổng inference.',
        'intro': 'Tích hợp sinh văn bản và hội thoại nhiều lượt qua API tương thích OpenAI có xác '
                 'thực, với tác vụ bất đồng bộ lưu trữ bền vững và các GPU worker cấu hình độc lập.',
        'primary': 'Khám phá tài liệu API',
        'secondary': 'Bắt đầu sử dụng',
        'notice': 'API tự triển khai cho lập trình viên, không phải dịch vụ inference công khai. CPU '
                  'mock trả kết quả giả lập; chế độ modal sử dụng GPU worker riêng đã bật. Thao tác '
                  'với job yêu cầu Bearer token.',
        'diagram_label': 'KIẾN TRÚC',
        'flow_client': 'Ứng dụng của bạn',
        'flow_gateway': 'CPU API gateway',
        'flow_workers': 'GPU theo yêu cầu',
        'store_role': 'Lưu trữ job',
        'security_role': 'Giới hạn · khóa xác thực',
        'terminal_title': 'TỔNG QUAN API',
        'public_label': 'công khai',
        'terminal_detail': 'Metadata công khai không kích hoạt GPU hoặc xác minh GPU sẵn sàng. Job có '
                           'xác thực chỉ trả kết quả thuộc client tương ứng. CPU mock dùng SQLite mặc '
                           'định.',
        'model_heading': 'Bốn mô hình. Một API thống nhất.',
        'model_desc': 'Mỗi cấu hình GPU đã bật có trọng số GGUF khóa revision riêng. So sánh câu trả '
                      'lời bằng các job sinh văn bản độc lập; endpoint benchmark chỉ dành cho CPU '
                      'mock. Catalog mock có ba ID; GPU sẵn sàng hay không phụ thuộc triển khai.',
        'model_label': 'MÔ HÌNH',
        'qwen_note': 'UD-IQ4_XS · Strata · GPU worker riêng (tham chiếu L40S)',
        'ornith_note': 'Q8_0 · llama.cpp · GPU worker riêng (tham chiếu L40S)',
        'nanbeige_note': 'Q8_0 · llama.cpp · GPU worker riêng (tham chiếu L40S)',
        'muse_note': 'Q8_0 · llama.cpp · GPU worker riêng (tham chiếu L40S)',
        'steps_heading': 'Bắt đầu sử dụng',
        'steps_desc': 'Triển khai gateway, kết nối ứng dụng và sinh văn bản qua job bất đồng bộ hoặc '
                      'Chat Completions.',
        'step1': 'Cấu hình gateway',
        'step1_body': 'Cấu hình Modal, PostgreSQL, Redis, Secrets riêng tư và GGUF Volumes đã xác '
                      'minh. Bắt đầu trên máy local với CPU mock.',
        'step2': 'Kết nối an toàn',
        'step2_body': 'Đọc GET /health và GET /v1/models không cần token. Sử dụng Bearer token riêng '
                      'khi sinh văn bản và truy xuất job.',
        'step3': 'Xử lý job bất đồng bộ',
        'step3_body': 'Gửi job sinh văn bản, kiểm tra GET /v1/jobs/{job_id} và phục hồi qua GET '
                      '/v1/jobs/by-request/{request_id}. Gửi lịch sử hội thoại cho yêu cầu nhiều lượt.',
        'deployment_link': 'Hướng dẫn triển khai',
        'client_link': 'Tài liệu API',
        'async_link': 'Hướng dẫn vận hành',
        'footer_note': 'Mã nguồn dự án theo MIT. Trọng số mô hình và thư viện có giấy phép riêng.',
        'footer_links': 'Chính sách sử dụng'}}

PAGE = Template(r"""<!doctype html>
<html lang="$lang">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#0c1322">
  <meta name="description" content="$intro">
  <meta name="color-scheme" content="dark">
  <title>Multi-Model LLM Text AI Inference · API</title>
  <style>
    :root{color-scheme:dark;--bg:#0c1322;--panel:#131f33;--line:#30415b;--ink:#f1f7ff;--muted:#a3b3c9;--mint:#85e7e1;--blue:#9eb9ff}
    *{box-sizing:border-box}html{scroll-behavior:smooth}
    body{margin:0;background:radial-gradient(ellipse 65% 36% at 91% -5%,#24456d80,transparent),radial-gradient(ellipse 55% 32% at -20% 32%,#164e5280,transparent),var(--bg);color:var(--ink);font:16px/1.62 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
    a{color:inherit;text-decoration:none}a:focus-visible{outline:3px solid var(--mint);outline-offset:4px;border-radius:5px}
    .shell{max-width:1160px;margin:auto;padding:0 30px}
    .top{border-bottom:1px solid #ffffff16}.nav{display:flex;align-items:center;justify-content:space-between;gap:20px;min-height:86px}
    .identity{display:flex;align-items:center;gap:13px;font-size:15px;font-weight:750;line-height:1.3;letter-spacing:.01em}
    .mark{width:39px;height:39px;flex:none;display:grid;place-items:center;border:1px solid #60dabe80;border-radius:12px;background:linear-gradient(140deg,#164a5b,#1c3458);color:var(--mint);font-size:22px;font-weight:800}
    .navlinks{display:flex;align-items:center;gap:26px;font-size:13px;color:#c9d7e8}
    .navlinks a:hover,.footer a:hover{color:var(--mint)}
    .lang{border:1px solid #536682;border-radius:999px;padding:8px 13px;white-space:nowrap}
    .hero{display:grid;grid-template-columns:minmax(0,1.12fr) minmax(320px,.88fr);align-items:center;gap:60px;padding:106px 0 95px}
    .eyebrow{margin:0 0 22px;color:var(--mint);font-size:12px;letter-spacing:.17em;font-weight:800}
    h1{overflow-wrap:anywhere;font-size:clamp(39px,4.8vw,64px);line-height:1.12;letter-spacing:-.048em;margin:0 0 26px;font-weight:800}
    h1 span{display:block;background:linear-gradient(110deg,var(--mint),#8caaff);background-clip:text;-webkit-background-clip:text;color:transparent}
    .intro{color:#bed0e5;font-size:18px;max-width:610px;margin:0 0 28px}
    .actions{display:flex;gap:12px;flex-wrap:wrap}
    .button{display:inline-flex;align-items:center;justify-content:center;gap:10px;border-radius:12px;padding:13px 18px;font-weight:750;font-size:14px;transition:transform .15s ease}
    .button:hover{transform:translateY(-2px)}.primary{background:var(--mint);color:#082132}.secondary{border:1px solid #677d98;color:#e6f0ff}
    .notice{margin:23px 0 0;max-width:590px;font-size:13px;color:var(--muted);border-left:2px solid #69a6d1;padding-left:13px}
    .visual{padding:26px;border:1px solid #3a5471;border-radius:22px;background:linear-gradient(150deg,#1b3047ee,#101a2b);box-shadow:0 25px 100px #0209186b}
    .visual-kicker{display:flex;justify-content:space-between;font-size:11px;letter-spacing:.14em;font-weight:750;color:#9db3cd;margin-bottom:21px}
    .dots{color:var(--mint);letter-spacing:2px}.path{display:grid;gap:10px}
    .node{border:1px solid #53708a;border-radius:12px;background:#1b3045;padding:13px 16px;display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:14px;font-weight:700}
    .node small{overflow-wrap:anywhere;font-size:11px;color:var(--mint);font-weight:650}.arrow{text-align:center;line-height:1;color:#90b2ca}
    .worker-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.worker-grid .node{align-items:flex-start;flex-direction:column;gap:5px;font-size:12px;line-height:1.35;min-width:0;overflow-wrap:anywhere}.worker-grid .node small{font-size:10px}
    .term{border:1px solid #41516a;background:#0b1626;border-radius:13px;padding:17px;margin-top:19px}
    .term-head{color:#91aac5;letter-spacing:.09em;font-size:10px;font-weight:750;margin-bottom:10px}
    .term code{color:#b3f5df;font:12px/1.7 ui-monospace,SFMono-Regular,Consolas,monospace;overflow-wrap:anywhere}
    .term p{font-size:11px;color:#a3b3c9;margin:10px 0 0}.term a{text-decoration:underline;text-underline-offset:3px}
    .section{padding:25px 0 82px}.section h2{font-size:clamp(27px,3vw,38px);letter-spacing:-.025em;line-height:1.18;margin:0 0 12px}
    .section-lead{color:var(--muted);max-width:750px;margin:0 0 27px}
    .cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.card{border:1px solid var(--line);border-radius:17px;background:linear-gradient(145deg,#17273b,#121e30);padding:27px}
    .tag{font-size:11px;font-weight:750;letter-spacing:.11em;color:var(--mint);margin:0 0 14px}.card h3{font-size:21px;line-height:1.3;margin:0 0 14px;overflow-wrap:anywhere}
    .card code{display:inline-block;font-size:12px;background:#0b1727;border:1px solid #334861;padding:5px 9px;color:#bad5f4;border-radius:7px;overflow-wrap:anywhere;max-width:100%}
    .card .sub{font-size:14px;color:var(--muted);margin:18px 0 0}
    .steps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:15px}.step{padding:22px 23px;border-left:2px solid #408f9e;background:#132337;border-radius:0 12px 12px 0}
    .num{font:700 12px ui-monospace,monospace;color:var(--mint)}.step h3{font-size:17px;margin:9px 0 8px}.step p{font-size:13px;color:var(--muted);margin:0 0 12px}.step a{font-size:13px;color:var(--mint);font-weight:700}
    .footer{border-top:1px solid #ffffff20;padding:28px 0 38px}.footer .shell{display:flex;justify-content:space-between;gap:22px;align-items:flex-start;color:var(--muted);font-size:12px}.footer p{margin:0;max-width:680px}
    @media(max-width:850px){.hero{grid-template-columns:1fr;gap:36px;padding:72px 0 75px}.visual{max-width:680px}.steps{grid-template-columns:1fr}.navlinks{gap:12px}}
    @media(max-width:590px){.shell{padding:0 18px}.nav{min-height:72px}.identity{font-size:12px;min-width:0}.mark{width:34px;height:34px}.navlinks{flex-wrap:wrap;justify-content:flex-end;gap:8px}.navlinks .extra{display:none}.hero{padding:56px 0 64px}.intro{font-size:16px}.visual{padding:18px}.cards{grid-template-columns:1fr}.footer .shell{display:block}.footer p{margin-bottom:11px}}
    @media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.button{transition:none}}
  </style>
</head>
<body>
  <header class="top">
    <nav class="shell nav" aria-label="$nav_label">
      <a class="identity" href="/" aria-label="Multi-Model LLM Text AI Inference">
        <span class="mark" aria-hidden="true">⌘</span><span>Multi-Model LLM Text<br>AI Inference</span>
      </a>
      <div class="navlinks">
        <a class="extra" href="$project" target="_blank" rel="noopener noreferrer">$nav_source</a>
        <a class="extra" href="/docs/api">$nav_guide</a>
        <a class="extra" href="/health">$health_link</a>
        <a class="lang" href="$other_url" hreflang="$other_lang">$switch_other</a>
      </div>
    </nav>
  </header>
  <main class="shell">
    <section class="hero" aria-labelledby="hero-heading">
      <div>
        <p class="eyebrow">$eyebrow</p>
        <h1 id="hero-heading">$headline_top <span>$headline_bottom</span></h1>
        <p class="intro">$intro</p>
        <div class="actions">
          <a class="button primary" href="/docs/api">$primary <span aria-hidden="true">→</span></a>
          <a class="button secondary" href="#start">$secondary <span aria-hidden="true">↓</span></a>
        </div>
        <p class="notice">$notice</p>
      </div>
      <div class="visual" id="architecture" role="group" aria-label="$diagram_label">
        <div class="visual-kicker"><span>$diagram_label</span><span class="dots" aria-hidden="true">● ● ●</span></div>
        <div class="path">
          <div class="node"><span>$flow_client</span><small>HTTPS</small></div>
          <div class="arrow" aria-hidden="true">↓</div>
          <div class="node"><span>$flow_gateway</span><small>FastAPI · Auth</small></div>
          <div class="worker-grid">
            <div class="node"><span>PostgreSQL</span><small>$store_role</small></div>
            <div class="node"><span>Redis</span><small>$security_role</small></div>
          </div>
          <div class="arrow" aria-hidden="true">↓</div>
          <div class="node"><span>$flow_workers</span><small>Modal</small></div>
          <div class="worker-grid">
            <div class="node"><span>Qwen3.8-Flash-Next</span><small>GPU · UD-IQ4_XS</small></div>
            <div class="node"><span>Ornith-1.5-35B-A3B</span><small>GPU · Q8_0</small></div>
            <div class="node"><span>Nanbeige4.3-33B</span><small>GPU · Q8_0</small></div>
            <div class="node"><span>Muse-Glimmer-30B</span><small>GPU · Q8_0</small></div>
          </div>
        </div>
        <div class="term">
          <div class="term-head">$terminal_title</div>
          <code>GET <a href="/health">/health</a> &nbsp; · &nbsp; GET <a href="/v1/models">/v1/models</a> · $public_label</code>
          <br><code>POST /v1/jobs/generations</code>
          <p>$terminal_detail</p>
        </div>
      </div>
    </section>

    <section class="section" id="models" aria-labelledby="models-heading">
      <h2 id="models-heading">$model_heading</h2>
      <p class="section-lead">$model_desc</p>
      <div class="cards">
        <article class="card">
          <p class="tag">$model_label 01 · QWEN</p>
          <h3>Qwen3.8-Flash-Next</h3>
          <code>qwen3p8_flash_next</code>
          <p class="sub">$qwen_note</p>
        </article>
        <article class="card">
          <p class="tag">$model_label 02 · ORNITH</p>
          <h3>Ornith-1.5-35B-A3B</h3>
          <code>ornith_1_5_35b_a3b</code>
          <p class="sub">$ornith_note</p>
        </article>
        <article class="card">
          <p class="tag">$model_label 03 · NANBEIGE</p>
          <h3>Nanbeige4.3-33B</h3>
          <code>nanbeige4_3_33b</code>
          <p class="sub">$nanbeige_note</p>
        </article>
        <article class="card">
          <p class="tag">$model_label 04 · MUSE</p>
          <h3>Muse-Glimmer-30B</h3>
          <code>muse_glimmer_30b</code>
          <p class="sub">$muse_note</p>
        </article>
      </div>
    </section>

    <section class="section" id="start" aria-labelledby="steps-heading">
      <h2 id="steps-heading">$steps_heading</h2>
      <p class="section-lead">$steps_desc</p>
      <div class="steps">
        <article class="step"><span class="num">01</span><h3>$step1</h3><p>$step1_body</p><a href="$deployment" target="_blank" rel="noopener noreferrer">$deployment_link ↗</a></article>
        <article class="step"><span class="num">02</span><h3>$step2</h3><p>$step2_body</p><a href="/docs/api">$client_link →</a></article>
        <article class="step"><span class="num">03</span><h3>$step3</h3><p>$step3_body</p><a href="$operations" target="_blank" rel="noopener noreferrer">$async_link ↗</a></article>
      </div>
    </section>
  </main>
  <footer class="footer">
    <div class="shell">
      <p>© Đăng Khoa · <a href="$project/blob/v1.0.0/LICENSE" target="_blank" rel="noopener noreferrer">MIT</a> · $footer_note</p>
      <a href="$usage" target="_blank" rel="noopener noreferrer">$footer_links ↗</a>
    </div>
  </footer>
</body>
</html>""")


def render_landing(language: str = "en") -> str:
    """Render static HTML; unsupported query values default to English."""
    locale = "vi" if language == "vi" else "en"
    suffix = ".vi" if locale == "vi" else ""
    values = {
        **COPY[locale],
        "lang": locale,
        "project": PROJECT_URL,
        "deployment": f"{PROJECT_URL}/blob/v1.0.0/docs/DEPLOYMENT{suffix}.md",
        "operations": f"{PROJECT_URL}/blob/v1.0.0/docs/OPERATIONS{suffix}.md",
        "usage": f"{PROJECT_URL}/blob/v1.0.0/docs/USAGE_POLICY{suffix}.md",
        "other_url": "/?lang=vi" if locale == "en" else "/?lang=en",
        "other_lang": "vi" if locale == "en" else "en",
    }
    return PAGE.substitute({key: escape(value, quote=True) for key, value in values.items()})
