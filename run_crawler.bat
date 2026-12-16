@echo off
chcp 65001 >nul
echo ============================================================
echo   VSLG SAIZA - AI VIDEO CRAWLER (NO WATERMARK)
echo   Douyin / Xiaohongshu / Kuaishou / Bilibili / Weibo
echo ============================================================
python -u "%~dp0vslg_ai_crawler\cli.py" %*
pause
