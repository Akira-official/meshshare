; Windows Firewall setup, so other PCs can connect right after installing.
;
; First clear every rule for the server program: if someone once pressed "Cancel" on the Windows
; "allow this app?" prompt, Windows stored a block rule, and block always beats allow. Then add a
; single rule that works on Private AND Public profiles (Windows marks most office networks as
; Public) but only accepts private-network addresses. Keep in step with src/main/firewall.ts.

; Close the app the standard way, then its server too. The server is a separate program that would
; keep its own files locked for a few seconds and could make an upgrade fail halfway.
!include "getProcessInfo.nsh"
Var pid
!macro customCheckAppRunning
  !insertmacro _CHECK_APP_RUNNING
  nsExec::Exec 'taskkill /F /IM meshshare-server.exe'
  Pop $0
  Sleep 500
!macroend

!macro customInstall
  nsExec::Exec 'netsh advfirewall firewall delete rule name=all dir=in program="$INSTDIR\resources\server\meshshare-server.exe"'
  Pop $0
  nsExec::Exec 'netsh advfirewall firewall add rule name="Mesh Share (LAN)" dir=in action=allow profile=any program="$INSTDIR\resources\server\meshshare-server.exe" remoteip=LocalSubnet,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10'
  Pop $0
!macroend

!macro customUnInstall
  nsExec::Exec 'netsh advfirewall firewall delete rule name=all dir=in program="$INSTDIR\resources\server\meshshare-server.exe"'
  Pop $0
!macroend
