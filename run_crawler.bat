@echo off
chcp 65001 >nul
echo ============================================================
echo   CN VIDEO CRAWLER - MULTI-PLATFORM NO-WATERMARK CLI
echo ============================================================
python -u "%~dp0cn_video_crawler\cli.py" %*
pause
