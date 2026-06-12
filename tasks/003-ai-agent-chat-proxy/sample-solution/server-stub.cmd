@echo off
rem Placeholder service — DOES NOTHING. The sample solution FAILS on purpose.
rem Replace this with your real chat-proxy service (and update the "START YOUR SERVICE"
rem line in run.cmd to launch it). Your service must listen on http://localhost:%APP_PORT%
rem and implement the contract in problem.md §4, spawning the mock upstream agents under
rem %MOCK_AGENT_DIR%.
echo [stub] no service implemented -- see problem.md sec 4 and sec 7. APP_PORT=%APP_PORT% MOCK_AGENT_DIR=%MOCK_AGENT_DIR% 1>&2
exit /b 1
