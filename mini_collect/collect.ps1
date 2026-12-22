param([int]$Limit=999,[int[]]$Only,[switch]$Expand)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$root=Join-Path $PWD 'results/roco'
$raw=Join-Path $root 'raw'
New-Item -ItemType Directory -Force $raw | Out-Null
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$A=[System.Windows.Automation.AutomationElement]
$S=[System.Windows.Automation.TreeScope]
$w=$A::RootElement.FindFirst($S::Children,[System.Windows.Automation.PropertyCondition]::new($A::NameProperty,'Roco攻略'))
if(!$w){throw "No window"}

$hw=[IntPtr]$w.Current.NativeWindowHandle
if((Get-Process -Id $w.Current.ProcessId).ProcessName -ne 'QQ'){throw 'Not QQ'}
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public class RC {
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")] public static extern void mouse_event(uint f,int x,int y,int d,int e);
 [DllImport("user32.dll")] public static extern short GetAsyncKeyState(int key);
 [DllImport("user32.dll")] public static extern void keybd_event(byte k,byte sc,int flags,int extra);
 [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(long p);
 [DllImport("user32.dll")] public static extern IntPtr GetAncestor(IntPtr h,int flags);
 [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h,int code);
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
'@
[void][RC]::SetProcessDPIAware()
[void][RC]::ShowWindow($hw,9)
[void][RC]::SetForegroundWindow($hw)
function PageText {
$docs=$w.FindAll($S::Descendants,[System.Windows.Automation.PropertyCondition]::new($A::ControlTypeProperty,[System.Windows.Automation.ControlType]::Document))
if($docs.Count -lt 2){return ''}
$best=''
foreach($doc in $docs){
  try{$t=$doc.GetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern).DocumentRange.GetText(-1)}catch{continue}
 if($t.Length -gt $best.Length){$best=$t}
}
return $best.Replace("`r",'')
}

function Check-Focus {
 if([RC]::GetAsyncKeyState(27) -lt 0 -or (Test-Path "$root/STOP")){throw '停止'}
 if([RC]::GetForegroundWindow() -ne $hw -or $w.Current.Name -ne 'Roco攻略'){throw '窗口失焦，停止'}
}
function Tap($x,$y){
 Check-Focus
 $r=$w.Current.BoundingRectangle
 if([math]::Abs($r.Height/$r.Width-1.773) -gt 0.08){throw '窗口比例不符'}
 $xx=[int]($r.Left+$x*$r.Width/414)
 $yy=[int]($r.Top+$y*$r.Height/734)
 if([RC]::GetAncestor([RC]::WindowFromPoint(([int64]$yy -shl 32) -bor ($xx -band 0xffffffffL)),2) -ne $hw){throw '窗口被遮挡'}
 [void][RC]::SetCursorPos($xx,$yy)
 Start-Sleep -Milliseconds 45
 Check-Focus
 [RC]::mouse_event(2,0,0,0,0)
 [RC]::mouse_event(4,0,0,0,0)
}
function Key($k){
 Check-Focus
 [RC]::keybd_event($k,0,0,0)
 [RC]::keybd_event($k,0,2,0)
}
function Wait-Page($pattern){
 for($i=0;$i -lt 35;$i++){
  Start-Sleep -Milliseconds 145
  Check-Focus
  $t=PageText
  if($t -match $pattern){return $t}
 }
 if($pattern -like '*取消*'){Write-Host ($t.Substring(0,55)) ($t.Substring([Math]::Max(0,$t.Length-90)))}
 throw "等待页面超时 $pattern"
}
function Expand-Notes($text,$id){
 # Only interact with the exact visible "expand" label inside the detail tab.
 for($pass=0;$pass -lt 20;$pass++){
  $detailText=($text -split '继续下拉刷新')[-1]
  if(!$Expand -or !$detailText.Contains('展开补充描述')){break}
  $found=$false
  $docs=$w.FindAll($S::Descendants,[System.Windows.Automation.PropertyCondition]::new($A::ControlTypeProperty,[System.Windows.Automation.ControlType]::Document))
  foreach($d in $docs){
   $range=$d.GetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern).DocumentRange
   if($range.GetText(-1) -notmatch "编号[:：]\s*$id\s+属性"){continue}
   $label=$d.FindFirst($S::Descendants,[System.Windows.Automation.PropertyCondition]::new($A::NameProperty,'展开补充描述'))
   if(!$label){continue}
   $label.GetCurrentPattern([System.Windows.Automation.ScrollItemPattern]::Pattern).ScrollIntoView()
   Start-Sleep -Milliseconds 380
   $r=$w.Current.BoundingRectangle
   $rr=@($label.Current.BoundingRectangle)
   if(!$rr.Count){break}
   $cx=($rr[0].Left+$rr[0].Width/2-$r.Left)*414/$r.Width
   $cy=($rr[0].Top+$rr[0].Height/2-$r.Top)*734/$r.Height
   Write-Host "展开按钮 $cx $cy"
   if($cx -lt 10 -or $cx -gt 395 -or $cy -lt 97 -or $cy -gt 732){break}
   Tap $cx $cy
   Start-Sleep -Milliseconds 275
   $updated=PageText
   if($updated -match "编号[:：]\s*$id\s+属性" -and ([regex]::Matches($updated,'展开补充描述')).Count -lt ([regex]::Matches($text,'展开补充描述')).Count){
    $text=$updated
    $found=$true
    break
   }
   break
  }
  break
 }
 return $text
}
function Save-Detail($text,$id,$suffix){
 if($Expand -and ($text -split '继续下拉刷新')[-1] -match '(?s)^\s*血脉.*?展开补充描述' -and (($text -split '继续下拉刷新')[-1] -split '觉醒所需材料')[0].Contains('展开补充描述')){
  $text=Expand-Notes $text $id
 }
 $start=$text.IndexOf('继续下拉刷新',$text.IndexOf('技能测试')+5)
 $start=$text.IndexOf('继续下拉刷新',$start+6)
 if($start -lt 0 -or $text -notmatch "编号[:：]\s*$id\s+属性"){throw '详情未通过校验'}
 $details=$text.Substring($start)
 if($details -notmatch '(?m)^技能\s*$' -or $details -notmatch '速度\d+'){throw '缺少技能段'}
 $file="$raw/$id$suffix.txt"
 [IO.File]::WriteAllText($file,$details)
 $intro=($text -split '宠物培养')[0]
 $slist=[regex]::Matches($intro,'(?m)^([^\n]+)\n(?:\[技能石\]\n)?(?:初始|\d+级)\n[^\n]+\n威力') | ForEach-Object {$_.Groups[1].Value}
 $moves=($intro -split '(?m)^宠物技能\s*$')[-1]
 if($moves.Length -lt 15000 -and $moves -notmatch '全部评论' -and $moves.Contains('威力')){
  [IO.File]::WriteAllText("$raw/$id.moves",$moves)
 }
 [IO.File]::WriteAllLines("$raw/$id.names",[string[]]@($slist))
 return $details
}
$search='(?s)取消.{0,25}宠物.{0,90}筛选'
$detail='编号[:：]\s*\d+\s+属性'
$talents=Import-Csv ../output/talents.csv
$targets=@(Import-Csv ../output/pets.csv)
if(Test-Path extras.csv){$targets+=@(Import-Csv extras.csv)}
$count=0
foreach($pet in $targets){
 $id=$pet.pet_id
 $name=$pet.pet
 if($Only -and [int]$id -notin $Only){continue}
 if(!$Only -and (Test-Path "$raw/$id.txt")){continue}
 if($count -ge $Limit){break}
 $count++
 Write-Host "$count $id $name"
 $t=PageText
 if($t -match $detail -and $t -notmatch "编号[:：]\s*$id\s+属性"){
  Tap 21 25
  $t=Wait-Page $search
 }
 if($t -match $search -and $t -notmatch $detail){
  Tap 100 85
  Start-Sleep -Milliseconds 100
  Check-Focus
  [RC]::keybd_event(17,0,0,0)
  try{Key 65}finally{[RC]::keybd_event(17,0,2,0)}
  Start-Sleep -Milliseconds 90
  foreach($c in $id.ToCharArray()){Key ([int]$c); Start-Sleep -Milliseconds 85}
  Key 13
  Start-Sleep -Milliseconds 430
  $t=Wait-Page "(?s)$id\s+取消.*筛选.*没有更多了"
  Tap 70 284
  $t=Wait-Page $detail
 }
 if($t -notmatch "编号[:：]\s*$id\s+属性"){throw "编号不一致 $id"}
 if($t -notmatch '(?m)^技能\s*$'){
  Tap 155 74
  $t=Wait-Page '(?s)\n技能\n.*速度\d+'
 }
 Start-Sleep -Milliseconds 210
 $t=PageText
 $body=Save-Detail $t $id ''
 $tabs=@()
 if($body -match '(?s)\n血脉\n(.*?)\n. 调整'){
  $labels=@($Matches[1].Split([char]10) | Where-Object {$_ -match '^[\p{L}·]+$'})
  if($labels.Count -gt 2){
   $tabs=@($labels[0..($labels.Count-2)] | ForEach-Object {[PSCustomObject]@{bloodline=$_}})
  }
 }
 if($tabs.Count -gt 1 -and $body -match '血脉'){
  $offset=16
  for($j=0;$j -lt $tabs.Count;$j++){
   $bn=$tabs[$j].bloodline
   $width=30+14*$bn.Length
   if($body -match ("\n"+[regex]::Escape($bn)+"\n") -and $body -notmatch ("\n"+[regex]::Escape($bn)+"\n. 调整")){
    Tap ($offset+15) 165
    Start-Sleep -Milliseconds 280
    $new=PageText
    if($new -match ("\n"+[regex]::Escape($bn)+"\n. 调整")){
     $null=Save-Detail $new $id "_$j"
    }
   }
   $offset+=$width+8
  }
 }
 Add-Content "$root/progress.log" "$id $name $($body.Length)"
}
