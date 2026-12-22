param([int]$Max=100,[string[]]$Skill)
Set-Location $PSScriptRoot
$src=Get-Content -Raw collect.ps1
. ([scriptblock]::Create($src.Substring(0,$src.IndexOf('function Expand-Notes')).Replace('$PSScriptRoot','$PWD')))
$skills=Join-Path $root 'independent'
New-Item -ItemType Directory -Force $skills|Out-Null
function Hit-Label($what){
 $nodes=$w.FindAll($S::Descendants,[System.Windows.Automation.PropertyCondition]::new($A::NameProperty,$what))
 if($nodes.Count -eq 0 -and $what.Contains('投稿')){
  $nodes=$w.FindAll($S::Descendants,[System.Windows.Automation.PropertyCondition]::new($A::ControlTypeProperty,[System.Windows.Automation.ControlType]::Text)) | Where-Object {$_.Current.Name.Trim().StartsWith($what)}
 }
 foreach($node in $nodes){
  $p=$node.Current.BoundingRectangle
  $r=$w.Current.BoundingRectangle
  if($what -ne '查看该技能的其他测试投稿' -and [Math]::Abs(($p.Left-$r.Left)*414/$r.Width-60) -gt 9){continue}
  $cy=($p.Top+$p.Height/2-$r.Top)*734/$r.Height
  $cx=($p.Left+$p.Width/2-$r.Left)*414/$r.Width
  if($cy -gt 166 -and $cy -lt 723 -and $cx -gt 8 -and $cx -lt 405){Tap $cx $cy;return $true}
 }
 return $false
}
$pending=Get-Content "$root/review.json" -Raw | ConvertFrom-Json
$names=@('毒菱陷阱','回天','冰天雪地')+@($pending | Where-Object {$_[2] -eq '页面未匹配技能'} | ForEach-Object {$_[3]} | Sort-Object -Unique)
if($Skill){$names=$Skill}
$num=0
foreach($name in $names){
 if($num -ge $Max){break}
 if($name -notmatch '^[\p{L}·]{1,16}$' -or (Test-Path "$skills/$name.txt")){continue}
 $num++
 Write-Host $num $name
 $t=PageText
 if($t -match '^技能资料' -and !$t.Contains("`n$name`n")){
  Tap 21 25
  $t=Wait-Page '召唤天气'
 }
 if($t -match '召唤天气' -and $t -match '取消'){
  Tap 114 85
  Start-Sleep -Milliseconds 160
  [RC]::keybd_event(17,0,0,0)
  try{Key 65}finally{[RC]::keybd_event(17,0,2,0)}
  Set-Clipboard -Value $name
  Start-Sleep -Milliseconds 100
  [RC]::keybd_event(17,0,0,0)
  try{Key 86}finally{[RC]::keybd_event(17,0,2,0)}
  Start-Sleep -Milliseconds 130
  Key 13
  Start-Sleep -Milliseconds 700
  $ok=$false
  $scrolls=0
  for($it=0;$it -lt 12;$it++){
   $t=PageText
   if($t.Contains("`n$name`n")){
    if(Hit-Label $name){$ok=$true;break}
    if($scrolls -lt 4 -and (($t -split '继续下拉刷新')[-1]).Contains("`n$name`n")){
     Check-Focus
     $rect=$w.Current.BoundingRectangle
     $xx=[int]($rect.Left+$rect.Width/2)
     $yy=[int]($rect.Top+$rect.Height*0.72)
     if([RC]::GetAncestor([RC]::WindowFromPoint(([int64]$yy -shl 32) -bor ($xx -band 0xffffffffL)),2) -ne $hw){throw '窗口被遮挡'}
     [void][RC]::SetCursorPos($xx,$yy)
     Check-Focus
     [RC]::mouse_event(2048,0,0,-240,0)
     $scrolls++
     Start-Sleep -Milliseconds 350
    }
   }
   Start-Sleep -Milliseconds 180
  }
  if(!$ok){Write-Host '无精确匹配';continue}
  $t=Wait-Page ("(?s)^技能资料.*?\n"+$name+"\n.*?速度\d+")
 }
 if($t -notmatch ("(?s)^技能资料.*?\n"+$name+"\n.*?速度\d+")){throw '未进入技能页'}
 for($attempt=0;$attempt -lt 9 -and !$t.Contains('其他测试投稿') -and !$t.Contains('拥有 「');$attempt++){
  Start-Sleep -Milliseconds 240
  $t=PageText
 }
 if($t.Contains('查看该技能的其他测试投稿')){
  if(Hit-Label '查看该技能的其他测试投稿'){
    Start-Sleep -Milliseconds 540
    $t=PageText
    for($attempt=0;$attempt -lt 8 -and !$t.Contains('收起该技能的其他测试投稿');$attempt++){
     Start-Sleep -Milliseconds 200
     $t=PageText
    }
  }else{Write-Host '未见投稿入口'}
 }
 if($t -notmatch '^技能资料'){throw '未载入'}
 $part=($t -split '拥有\s*「|全部评论|热门评论|继续下拉刷新')[0]
 if($part.Contains('收起该技能的其他测试投稿') -or !$part.Contains('暂无测试')){
  [IO.File]::WriteAllText("$skills/$name.txt",$part)
 }else{
  Write-Host '无展开资料'
  if($part.Contains('暂无测试')){[IO.File]::WriteAllText("$skills/$name.brief",($part -split '暂无测试')[0])}
 }
}
