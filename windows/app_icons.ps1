$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class DeckIcon {
  [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
  public struct Info { public IntPtr hIcon; public int iIcon; public uint dwAttributes;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst=260)] public string name;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst=80)] public string type; }
  [DllImport("shell32.dll", CharSet=CharSet.Unicode)]
  public static extern IntPtr SHGetFileInfo(string path,uint attrs,out Info info,uint size,uint flags);
  [DllImport("user32.dll")] public static extern bool DestroyIcon(IntPtr h);
}
'@
$paths=[Console]::In.ReadToEnd() | ConvertFrom-Json
$out=@{}
foreach($p in $paths.PSObject.Properties){
  $info=New-Object DeckIcon+Info
  try{
    if(-not [IO.File]::Exists([string]$p.Value)){continue}
    $r=[DeckIcon]::SHGetFileInfo([string]$p.Value,0,[ref]$info,[Runtime.InteropServices.Marshal]::SizeOf($info),0x100)
    if($info.hIcon -eq [IntPtr]::Zero){continue}
    $ic=[Drawing.Icon]::FromHandle($info.hIcon)
    try{
      $bmp=$ic.ToBitmap()
      try{$ms=New-Object IO.MemoryStream;try{$bmp.Save($ms,[Drawing.Imaging.ImageFormat]::Png);$out[$p.Name]=[Convert]::ToBase64String($ms.ToArray())}finally{$ms.Dispose()}}finally{$bmp.Dispose()}
    }finally{$ic.Dispose()}
  }catch{}finally{if($info.hIcon -ne [IntPtr]::Zero){[void][DeckIcon]::DestroyIcon($info.hIcon)}}
}
$out | ConvertTo-Json -Compress
