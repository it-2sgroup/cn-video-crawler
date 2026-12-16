@echo off
chcp 65001 >nul
echo ====================================================================
echo   VSLG SAIZA - MEGA VERTICAL 9:16 TIKTOK CN CRAWLER (ZERO YOUTUBE)
echo   Douyin / Bilibili Shorts / Xiaohongshu / Weibo / Haokan / Ixigua
echo ====================================================================
python -u "%~dp0vslg_ai_crawler\mega_vertical_cn_crawler.py" --max-new 300 --page-start 4 %*
pause
