@echo off
chcp 65001 >nul
setlocal

:: ==================== 配置 ====================
set "HOME=D:\code\opensource\xiaohongshu-skills"
set "LOG=%HOME%\run_log.txt"
:: ==============================================

:: 日志开头
echo ============================================== >> "%LOG%"
echo 执行时间：%date% %time% >> "%LOG%"
echo 切换目录：%HOME% >> "%LOG%"

:: 进入项目目录
D:
cd "%HOME%"

:: 【关键】不要用 activate，直接调用虚拟环境python
echo 开始执行脚本...
echo 开始执行脚本... >> "%LOG%"
.\.venv\Scripts\python.exe .\scripts\search_follow_comment_cli.py >> "%LOG%" 2>&1

:: 记录结果
echo 执行完成，返回码：%errorlevel% >> "%LOG%"
echo 执行完成，返回码：%errorlevel%
echo. >> "%LOG%"
endlocal
exit