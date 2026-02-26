"""
Alert and Notification System
Supports: Console, Telegram, Desktop, File, Web Dashboard
"""
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import sys
import os
import json
import threading

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import settings
from data.database import OIDatabase


class Notifier:
    """Handles alerts and notifications"""

    def __init__(self):
        """Initialize notifier"""
        self.db = OIDatabase()
        self.last_alert_times = {}  # Track alert times to avoid spam

    # ========================================================================
    # ALERT GENERATION
    # ========================================================================

    def create_alert(self, alert_type: str, severity: str, message: str,
                    data: Dict = None) -> int:
        """
        Create an alert in database

        Args:
            alert_type: Type of alert (e.g., 'oi_spike', 'flow_reversal', 'signal')
            severity: 'low', 'medium', 'high', 'critical'
            message: Alert message
            data: Additional data as dictionary

        Returns:
            Alert ID
        """
        # Check if we should throttle this alert type
        if not self._should_send_alert(alert_type):
            return None

        timestamp = datetime.now()

        # Insert alert into database
        alert_id = self.db.insert_alert(
            timestamp=timestamp,
            alert_type=alert_type,
            severity=severity,
            message=message,
            data=data
        )

        # Update last alert time
        self.last_alert_times[alert_type] = timestamp

        # Send notification immediately if enabled
        if settings.ENABLE_NOTIFICATIONS and alert_id:
            self.send_notification(alert_id)

        return alert_id

    def _should_send_alert(self, alert_type: str) -> bool:
        """Check if enough time has passed since last alert of this type"""
        if alert_type not in self.last_alert_times:
            return True

        last_time = self.last_alert_times[alert_type]
        min_interval = timedelta(minutes=settings.MIN_ALERT_INTERVAL_MINUTES)

        return datetime.now() - last_time >= min_interval

    # ========================================================================
    # NOTIFICATION SENDING
    # ========================================================================

    def send_notification(self, alert_id: int) -> bool:
        """Send notification for an alert"""
        try:
            # Get alert data
            alerts = [a for a in self.db.get_unnotified_alerts() if a['id'] == alert_id]
            if not alerts:
                return False

            alert = alerts[0]

            # Send via configured methods
            success = False
            for method in settings.NOTIFICATION_METHODS:
                if method == 'console':
                    success = self._send_console_notification(alert)
                elif method == 'telegram':
                    success = self._send_telegram_notification(alert)
                elif method == 'desktop':
                    success = self._send_desktop_notification(alert)
                elif method == 'email':
                    success = self._send_email_notification(alert)
                elif method == 'file':
                    success = self._send_file_notification(alert)
                elif method == 'sound':
                    success = self._send_sound_notification(alert)

            # Mark as notified
            if success:
                self.db.mark_alert_notified(alert_id)

            return success

        except Exception as e:
            print(f"Error sending notification: {e}")
            return False

    def _send_console_notification(self, alert: Dict) -> bool:
        """Print alert to console"""
        severity_emoji = {
            'low': '[INFO]',
            'medium': '[WARNING]',
            'high': '[SPIKE]',
            'critical': '[ALERT]'
        }

        emoji = severity_emoji.get(alert['severity'], '[NOTICE]')
        timestamp = alert['timestamp']

        print(f"\n{'='*70}")
        print(f"{emoji} ALERT [{alert['severity'].upper()}] - {alert['alert_type']}")
        print(f"{'='*70}")
        print(f"Time: {timestamp}")
        print(f"\n{alert['message']}")
        print(f"{'='*70}\n")

        return True

    def _send_telegram_notification(self, alert: Dict) -> bool:
        """Send alert via Telegram"""
        try:
            bot_token = getattr(settings, 'TELEGRAM_BOT_TOKEN', None)
            chat_id = getattr(settings, 'TELEGRAM_CHAT_ID', None)

            if not bot_token or not chat_id:
                return False

            import requests

            # Format message for Telegram
            severity_emoji = {
                'low': 'ℹ️',
                'medium': '⚠️',
                'high': '🔥',
                'critical': '🚨'
            }
            emoji = severity_emoji.get(alert['severity'], '📢')

            message = f"{emoji} *{alert['alert_type'].upper()}*\n\n"
            message += alert['message'].replace('$', '\\$')  # Escape $ for Markdown

            url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
            payload = {
                'chat_id': chat_id,
                'text': message,
                'parse_mode': 'Markdown'
            }

            response = requests.post(url, json=payload, timeout=10)

            if response.status_code == 200:
                print(f"[OK] Telegram notification sent")
                return True
            else:
                print(f"[ERROR] Telegram failed: {response.text}")
                return False

        except ImportError:
            print("[ERROR] 'requests' package not installed. Run: pip install requests")
            return False
        except Exception as e:
            print(f"[ERROR] Telegram notification failed: {e}")
            return False

    def _send_desktop_notification(self, alert: Dict) -> bool:
        """Send Windows desktop notification"""
        title = f"BTC OI Alert - {alert['alert_type'].upper()}"
        msg = alert['message'][:180] + "..." if len(alert['message']) > 180 else alert['message']
        msg = msg.replace('\n', ' | ')  # Replace newlines for toast

        # Try plyer first (most reliable cross-platform)
        try:
            from plyer import notification
            notification.notify(
                title=title,
                message=msg,
                app_name="BTC OI Trader",
                timeout=10
            )
            print(f"[OK] Desktop notification sent")
            return True
        except Exception:
            pass

        # Fallback to win10toast (without threading to avoid errors)
        try:
            from win10toast import ToastNotifier
            toaster = ToastNotifier()
            toaster.show_toast(title, msg, duration=5, threaded=False)
            print(f"[OK] Desktop notification sent")
            return True
        except Exception:
            pass

        # Final fallback: Windows PowerShell native toast
        try:
            import subprocess
            short_msg = msg[:120].replace('"', "'")

            ps_script = f'''
            Add-Type -AssemblyName System.Windows.Forms
            $balloon = New-Object System.Windows.Forms.NotifyIcon
            $balloon.Icon = [System.Drawing.SystemIcons]::Information
            $balloon.BalloonTipTitle = "{title}"
            $balloon.BalloonTipText = "{short_msg}"
            $balloon.Visible = $true
            $balloon.ShowBalloonTip(5000)
            '''

            subprocess.Popen(
                ['powershell', '-Command', ps_script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            print(f"[OK] Desktop notification sent (PowerShell)")
            return True
        except Exception as e:
            print(f"[ERROR] Desktop notification failed: {e}")
            return False

    def _send_sound_notification(self, alert: Dict) -> bool:
        """Play sound alert"""
        try:
            import winsound

            # Different sounds for different severities
            if alert['severity'] == 'critical':
                winsound.Beep(1000, 500)  # Higher pitch, longer
                winsound.Beep(1000, 500)
            elif alert['severity'] == 'high':
                winsound.Beep(800, 300)
                winsound.Beep(800, 300)
            else:
                winsound.Beep(600, 200)

            return True
        except Exception as e:
            print(f"[ERROR] Sound notification failed: {e}")
            return False

    def _send_email_notification(self, alert: Dict) -> bool:
        """Send alert via email"""
        # TODO: Implement email sending
        print("Email notification would be sent here")
        return True

    def _send_file_notification(self, alert: Dict) -> bool:
        """Write alert to a file"""
        try:
            alert_file = "logs/alerts.txt"
            os.makedirs(os.path.dirname(alert_file), exist_ok=True)

            with open(alert_file, 'a') as f:
                f.write(f"\n{'='*70}\n")
                f.write(f"[{alert['severity'].upper()}] {alert['alert_type']}\n")
                f.write(f"Time: {alert['timestamp']}\n")
                f.write(f"{alert['message']}\n")
                f.write(f"{'='*70}\n")

            return True

        except Exception as e:
            print(f"Error writing alert to file: {e}")
            return False

    # ========================================================================
    # SPECIFIC ALERT TYPES
    # ========================================================================

    def alert_oi_spike(self, strike: float, option_type: str, change_percent: float,
                      change_amount: float, timeframe: str):
        """Alert for OI spike"""
        message = (
            f"[SPIKE] {option_type.upper()} OI SPIKE DETECTED!\n"
            f"Strike: ${strike:,.0f}\n"
            f"Change: +{change_percent:.1f}% ({change_amount:+,.0f} contracts)\n"
            f"Timeframe: {timeframe}"
        )

        severity = 'high' if change_percent > 50 else 'medium'

        self.create_alert(
            alert_type='oi_spike',
            severity=severity,
            message=message,
            data={
                'strike': strike,
                'option_type': option_type,
                'change_percent': change_percent,
                'change_amount': change_amount,
                'timeframe': timeframe
            }
        )

    def alert_flow_reversal(self, previous_direction: str, current_direction: str,
                           magnitude: float):
        """Alert for flow reversal"""
        message = (
            f"[REVERSAL] FLOW REVERSAL DETECTED!\n"
            f"{previous_direction.upper()} -> {current_direction.upper()}\n"
            f"Magnitude: {magnitude:,.0f} contracts\n"
            f"This indicates a potential trend change!"
        )

        self.create_alert(
            alert_type='flow_reversal',
            severity='high',
            message=message,
            data={
                'previous_direction': previous_direction,
                'current_direction': current_direction,
                'magnitude': magnitude
            }
        )

    def alert_trading_signal(self, signal: Dict):
        """Alert for new trading signal"""
        if signal['signal'] == 'NEUTRAL':
            return  # Don't alert on neutral signals

        message = (
            f"TRADING SIGNAL GENERATED\n\n"
            f"Signal: {signal['signal']}\n"
            f"Confidence: {signal['confidence']}%\n"
            f"Entry: ${signal['entry_price']:,.2f}\n"
        )

        if 'target_price' in signal:
            message += f"Target: ${signal['target_price']:,.2f}\n"
            message += f"Stop Loss: ${signal['stop_loss']:,.2f}\n"
            message += f"R/R: 1:{signal['risk_reward']:.2f}\n"
            message += f"Position Size: {signal['position_size_percent']}%\n"

        message += f"\nReason:\n{signal['reason']}"

        severity = 'critical' if signal['confidence'] >= 80 else 'high'

        self.create_alert(
            alert_type='trading_signal',
            severity=severity,
            message=message,
            data=signal
        )

    def alert_max_pain_proximity(self, current_price: float, max_pain: float,
                                 distance_percent: float):
        """Alert when price is near max pain"""
        message = (
            f"[TARGET] PRICE NEAR MAX PAIN\n"
            f"Current Price: ${current_price:,.2f}\n"
            f"Max Pain: ${max_pain:,.0f}\n"
            f"Distance: {abs(distance_percent):.2f}%\n"
            f"Price may gravitate toward max pain level!"
        )

        self.create_alert(
            alert_type='max_pain_proximity',
            severity='medium',
            message=message,
            data={
                'current_price': current_price,
                'max_pain': max_pain,
                'distance_percent': distance_percent
            }
        )

    def alert_gamma_squeeze_setup(self, strike: float, oi_amount: float,
                                  distance_percent: float):
        """Alert for potential gamma squeeze"""
        message = (
            f"[!!] GAMMA SQUEEZE SETUP DETECTED!\n"
            f"Strike: ${strike:,.0f}\n"
            f"Call OI: {oi_amount:,.0f} contracts\n"
            f"Distance: {abs(distance_percent):.1f}%\n"
            f"Heavy call accumulation near current price - squeeze potential!"
        )

        self.create_alert(
            alert_type='gamma_squeeze',
            severity='critical',
            message=message,
            data={
                'strike': strike,
                'oi_amount': oi_amount,
                'distance_percent': distance_percent
            }
        )

    def alert_divergence(self, price_direction: str, oi_direction: str):
        """Alert for price/OI divergence"""
        message = (
            f"[WARNING] DIVERGENCE DETECTED\n"
            f"Price: {price_direction}\n"
            f"OI Flow: {oi_direction}\n"
            f"Price and OI flow are diverging - proceed with caution!"
        )

        self.create_alert(
            alert_type='divergence',
            severity='medium',
            message=message,
            data={
                'price_direction': price_direction,
                'oi_direction': oi_direction
            }
        )

    # ========================================================================
    # BULK PROCESSING
    # ========================================================================

    def process_pending_notifications(self):
        """Process and send all pending notifications"""
        alerts = self.db.get_unnotified_alerts()

        if not alerts:
            return 0

        sent_count = 0
        for alert in alerts:
            if self.send_notification(alert['id']):
                sent_count += 1

        return sent_count

    def generate_summary_report(self) -> str:
        """Generate a summary report of recent activity"""
        try:
            # Get recent signals
            signals = self.db.get_recent_signals(5)

            # Get recent metrics
            metrics = self.db.get_metrics_history(hours_back=24)

            report = "="*70 + "\n"
            report += "BITCOIN OI TRADER - SUMMARY REPORT\n"
            report += "="*70 + "\n\n"

            report += f"Report Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"

            # Recent signals
            report += "RECENT SIGNALS (Last 5):\n"
            report += "-" * 70 + "\n"
            if signals:
                for sig in signals:
                    report += f"{sig['timestamp']} - {sig['signal_type']} ({sig['confidence']}%)\n"
            else:
                report += "No recent signals\n"

            report += "\n"

            # Current metrics
            if metrics:
                latest = metrics[-1]
                report += "CURRENT METRICS:\n"
                report += "-" * 70 + "\n"
                report += f"BTC Price: ${latest['underlying_price']:,.2f}\n"
                report += f"Total Call OI: {latest['total_call_oi']:,.0f}\n"
                report += f"Total Put OI: {latest['total_put_oi']:,.0f}\n"
                report += f"P/C Ratio: {latest['put_call_ratio']:.2f}\n"
                report += f"Max Pain: ${latest['max_pain_strike']:,.0f}\n"

            report += "\n" + "="*70 + "\n"

            return report

        except Exception as e:
            return f"Error generating report: {e}"


# ============================================================================
# USAGE EXAMPLE
# ============================================================================
if __name__ == "__main__":
    """Test the notifier"""
    notifier = Notifier()

    # Test different alert types
    print("Testing alert system...\n")

    # OI Spike
    notifier.alert_oi_spike(45000, 'call', 35.5, 8500, '1h')

    # Flow Reversal
    notifier.alert_flow_reversal('bearish', 'bullish', 12000)

    # Summary report
    print("\n" + notifier.generate_summary_report())
