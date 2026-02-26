# Fix Network Disconnection During Sleep/Hibernate

## Problem
When PC goes to sleep/hibernate, Windows turns off network adapters to save power. This causes gaps in OI data collection even if Task Scheduler wakes the PC.

## Solutions

### Option 1: Automated Fix (Recommended) ⚡

**Run as Administrator:**
```
Right-click fix_network_sleep.bat → Run as administrator
```

This will automatically:
- ✅ Prevent network adapter from being turned off during sleep
- ✅ Keep WiFi/Ethernet active in sleep mode
- ✅ Enable Wake-on-LAN if supported
- ✅ Configure power plan to maintain network connectivity

---

### Option 2: Manual Fix (GUI Method) 🖱️

If you prefer to do it manually through Windows settings:

#### Step 1: Disable Network Adapter Power Saving

1. **Open Device Manager**
   - Press `Win + X` → Device Manager

2. **Find Your Network Adapter**
   - Expand "Network adapters"
   - Find your active adapter (usually "Intel", "Realtek", or "WiFi")

3. **Configure Power Settings**
   - Right-click adapter → Properties
   - Go to "Power Management" tab
   - **UNCHECK** ☐ "Allow the computer to turn off this device to save power"
   - **CHECK** ☑ "Allow this device to wake the computer"
   - Click OK

#### Step 2: Configure Power Plan

1. **Open Power Options**
   - Press `Win + R` → type `powercfg.cpl` → Enter

2. **Edit Active Plan**
   - Click "Change plan settings" for your active plan
   - Click "Change advanced power settings"

3. **Configure Wireless Adapter Settings**
   - Expand "Wireless Adapter Settings"
   - Expand "Power Saving Mode"
   - Set both "On battery" and "Plugged in" to **Maximum Performance**
   - Click OK

4. **Configure Sleep Settings** (Optional but recommended)
   - Expand "Sleep"
   - Expand "Allow wake timers"
   - Set both to **Enable**
   - This allows Task Scheduler to wake PC

---

### Option 3: PowerShell Commands (Quick) ⚡

Run these commands in **PowerShell (Admin)**:

```powershell
# Disable power saving on all active network adapters
Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | ForEach-Object {
    $adapter = $_
    $powerMgmt = Get-CimInstance -ClassName MSPower_DeviceEnable -Namespace root/wmi |
        Where-Object { $_.InstanceName -like "*$($adapter.InterfaceGuid)*" }
    if ($powerMgmt -and $powerMgmt.Enable) {
        Set-CimInstance -InputObject $powerMgmt -Property @{Enable=$false}
        Write-Host "Disabled power saving for: $($adapter.Name)"
    }
}

# Configure power plan to prevent WiFi sleep
$plan = (powercfg /getactivescheme) -match 'GUID: ([a-f0-9-]+)'
$planGuid = $matches[1]
powercfg /setacvalueindex $planGuid 19cbb8fa-5279-450e-9fac-8a3d5fedd0c1 12bbebe6-58d6-4636-95bb-3217ef867c1a 0
powercfg /setdcvalueindex $planGuid 19cbb8fa-5279-450e-9fac-8a3d5fedd0c1 12bbebe6-58d6-4636-95bb-3217ef867c1a 0
powercfg /setactive $planGuid
Write-Host "Power plan updated"
```

---

## Verification

After applying the fix, test it:

1. **Put PC to sleep** for 10-15 minutes
2. **Wake it up** and run:
   ```bash
   cd "d:\Claude code\bitcoin_OI"
   python collect_oi_snapshots.py --stats
   ```
3. **Check for gaps** in the database - there should be no missing snapshots

---

## Additional Tips

### For Desktop PCs with Ethernet:
- Ethernet usually stays connected during sleep if configured properly
- Make sure "Allow this device to wake the computer" is enabled

### For Laptops with WiFi:
- WiFi is more likely to disconnect during sleep
- Some WiFi adapters don't support staying connected in sleep mode
- Consider using **Sleep** instead of **Hibernate** (Sleep maintains network better)

### If Gaps Still Occur:
1. Check if your router supports Wake-on-LAN
2. Use **Sleep** mode instead of **Hibernate**
3. Set "Sleep after" to a longer time (e.g., 2-4 hours) in Power Options
4. Consider running PC 24/7 for critical data collection

---

## What Each Setting Does

| Setting | Effect |
|---------|--------|
| Turn off device to save power | **OFF** = Keeps adapter powered during sleep |
| Allow device to wake computer | **ON** = Network activity can wake PC |
| Wireless Power Saving Mode | **Max Performance** = Prevents WiFi sleep |
| Allow wake timers | **Enabled** = Task Scheduler can wake PC |

---

**Note:** After changing these settings, **restart your PC** for all changes to take effect.
