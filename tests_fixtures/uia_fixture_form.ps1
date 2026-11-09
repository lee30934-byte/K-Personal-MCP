# UIA 회귀 테스트용 창. 최소화 상태로 띄워 사용자 포커스를 뺏지 않는다.
param([string]$Title = "KDA-UIA-Fixture", [int]$Seconds = 120)
Add-Type -AssemblyName System.Windows.Forms
$form = New-Object System.Windows.Forms.Form
$form.Text = $Title
$form.ShowInTaskbar = $false
$form.WindowState = [System.Windows.Forms.FormWindowState]::Minimized
$form.Width = 360; $form.Height = 200

$box = New-Object System.Windows.Forms.TextBox
$box.Name = "fixtureInput"; $box.AccessibleName = "fixtureInput"
$box.Left = 10; $box.Top = 10; $box.Width = 300
$form.Controls.Add($box)

$label = New-Object System.Windows.Forms.Label
$label.Name = "fixtureStatus"; $label.AccessibleName = "fixtureStatus"
$label.Text = "idle"; $label.Left = 10; $label.Top = 80; $label.Width = 300
$form.Controls.Add($label)

$button = New-Object System.Windows.Forms.Button
$button.Text = "fixtureButton"; $button.AccessibleName = "fixtureButton"
$button.Left = 10; $button.Top = 40; $button.Width = 120
$button.Add_Click({ $label.Text = "clicked:" + $box.Text; $label.AccessibleName = "fixtureStatus " + $label.Text })
$form.Controls.Add($button)

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = $Seconds * 1000
$timer.Add_Tick({ $form.Close() })
$timer.Start()
[void]$form.ShowDialog()
