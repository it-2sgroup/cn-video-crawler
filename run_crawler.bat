@echo off
chcp 65001 >nul
pushd "%~dp0"
python -X utf8 -u -m cn_video_crawler %*
popd
pause
