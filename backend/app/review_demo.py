from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

@router.get("/review-demo", response_class=HTMLResponse)
def review_demo():
    return HTMLResponse(
        """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Insta Multi Publisher — Meta review demo</title>
<style>
body{font:16px/1.55 Arial,sans-serif;background:#f5f6fa;color:#202431;margin:0;padding:24px}
main{max-width:720px;margin:7vh auto;background:#fff;padding:32px;border-radius:18px;box-shadow:0 8px 30px #18213a12}
h1{font-size:28px;margin-top:0} .step{padding:12px 0;border-bottom:1px solid #eceef3}
a.cta{display:inline-block;background:#0866ff;color:white;text-decoration:none;padding:14px 22px;border-radius:10px;font-weight:bold;margin:18px 0}
small{color:#626b7a}
</style></head>
<body><main>
<h1>Insta Multi Publisher</h1>
<p><strong>Meta App Review demonstration</strong></p>
<p>This demonstration shows how the app uses Facebook Login and the <code>pages_show_list</code> permission to retrieve the Facebook Pages managed by the signed-in user and identify linked Instagram professional accounts.</p>
<div class="step">1. Select “Continue with Facebook” below.</div>
<div class="step">2. Sign in with a Facebook account that manages a Page connected to an Instagram Business or Creator account.</div>
<div class="step">3. Review and grant the permissions requested by Meta.</div>
<div class="step">4. After authorization, this page's callback displays the Pages returned by Meta and any Instagram professional accounts shared with the app.</div>
<a class="cta" href="/auth/login">Continue with Facebook</a>
<p><small>Only real data returned by Meta is displayed. No Facebook password is collected by this website. Authorization is handled by Meta.</small></p>
</main></body></html>"""
    )
