@echo off
chcp 65001 >nul
echo ====================================================================
echo   CN VIDEO CRAWLER - MULTI-PLATFORM VERTICAL 9:16 TIKTOK HARVESTER
echo   Douyin / Bilibili Shorts / Xiaohongshu / Weibo / Haokan / Ixigua
echo ====================================================================
python -u "%~dp0cn_video_crawler\vertical_crawler.py" %*
pause
