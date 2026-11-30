Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
strDir = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = strDir
WshShell.Environment("Process")("UV_INDEX_URL") = "https://pypi.tuna.tsinghua.edu.cn/simple"

userProfile = WshShell.ExpandEnvironmentStrings("%USERPROFILE%")
localAppData = WshShell.ExpandEnvironmentStrings("%LOCALAPPDATA%")

uvCmd = "uv"
If fso.FileExists(userProfile & "\.local\bin\uv.exe") Then
    uvCmd = """" & userProfile & "\.local\bin\uv.exe"""
ElseIf fso.FileExists(localAppData & "\Microsoft\WinGet\Links\uv.exe") Then
    uvCmd = """" & localAppData & "\Microsoft\WinGet\Links\uv.exe"""
ElseIf fso.FileExists(userProfile & "\.cargo\bin\uv.exe") Then
    uvCmd = """" & userProfile & "\.cargo\bin\uv.exe"""
End If

WshShell.Run uvCmd & " run vibe_ptt.py --hotkey f8", 0, False
