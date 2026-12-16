import os
import sys
import psutil
from discord.ext import tasks

# NOTE: Don't pip-install on every boot — it adds 5-20s to startup.
# Dependencies are installed via requirements.txt at deploy time.
# Only ensure PyNaCl (voice) exists, without upgrading pip.
try:
    import nacl  # noqa: F401  (PyNaCl)
except ImportError:
    os.system(f"{sys.executable} -m pip install PyNaCl")
from src.core.events import bot
from dotenv import load_dotenv

@tasks.loop(minutes=1)
async def memory_monitor():
    if getattr(bot, 'is_test_bot', False): return
    try:
        # Check the bot process's RAM usage in MB
        process = psutil.Process(os.getpid())
        mem_mb = process.memory_info().rss / 1024 / 1024
        
        # If the bot itself is using more than 500MB, auto-restart to prevent OOM
        # (120MB on small 128MB hosts — a clean restart beats the host SIGKILL).
        limit_mb = 120.0 if os.getenv("SMALL_HOST", "1") == "1" else 500.0
        if mem_mb >= limit_mb:
            print(f"CRITICAL: Bot RAM usage is high ({mem_mb:.1f} MB). Auto-restarting...")
            try:
                from src.core.config import OWNER_ID
                owner = await bot.fetch_user(OWNER_ID)
                if owner:
                    await owner.send(f"⚠️ **CRITICAL ALERT:** Bot RAM usage reached **{mem_mb:.1f} MB**.\nThe bot is now auto-restarting to prevent a crash.")
            except Exception as e:
                print(f"Failed to DM owner: {e}")
            os._exit(0)
    except Exception as e:
        print(f"Error in memory monitor: {e}")

@tasks.loop(seconds=5)
async def restart_watchdog():
    if getattr(bot, 'is_test_bot', False): return
    if getattr(bot, 'is_restarting', False):
        return
        
    if os.path.exists('.restart_flag'):
        print(f"[{bot.user.name}] Found .restart_flag! Initiating 1-minute graceful shutdown...")
        try:
            os.remove('.restart_flag')
        except:
            pass
            
        import time
        bot.is_restarting = time.time() + 60
        bot.restart_reason = "Applying new updates"
        try:
            status_cog = bot.get_cog("StatusCog")
            if status_cog:
                await status_cog.force_update_statuses()
                
            import discord
            await bot.change_presence(
                status=discord.Status.do_not_disturb, 
                activity=discord.Game(name="Restarting in 1 min...")
            )
        except Exception:
            pass
            
        import asyncio
        for _ in range(60):
            if not getattr(bot, 'is_restarting', False):
                print(f"[{bot.user.name}] Restart cancelled by owner.")
                return
            await asyncio.sleep(1)
        
        # Bounded shutdown: bot.close() can hang (voice/gateway), which leaves
        # the old session lingering with a stale "Restarting..." presence.
        print(f"[{bot.user.name}] Restart countdown finished, shutting down...")
        try:
            if getattr(bot, 'session', None):
                await bot.session.close()
            await asyncio.wait_for(bot.close(), timeout=10)
        except Exception as e:
            print(f"Shutdown error (forcing exit anyway): {e}")
        finally:
            os._exit(0)

@tasks.loop(hours=24)
async def inactive_purge_task():
    if getattr(bot, 'is_test_bot', False): return
    from src.core.events import run_inactive_purge
    await run_inactive_purge()

@bot.listen('on_ready')
async def on_ready_monitor():
    if not memory_monitor.is_running():
        memory_monitor.start()
        print(f"\033[92mMemory monitor started.\033[0m")
        
    if not restart_watchdog.is_running():
        restart_watchdog.start()
        print(f"\033[92mRestart watchdog started.\033[0m")
        
    if not inactive_purge_task.is_running():
        inactive_purge_task.start()
        print(f"\033[92mInactive purge task started.\033[0m")
        
    from src.core.database import db_pool
    import json
    if db_pool:
        try:
            async with db_pool.acquire() as conn:
                row = await conn.fetchrow("SELECT value FROM global_settings WHERE key = 'restart_notifs'")
                if row and row['value']:
                    try:
                        users = json.loads(row['value'])
                        if users:
                            # Opt-outs never get the back-online ping.
                            skipped = set()
                            try:
                                orow = await conn.fetchrow("SELECT value FROM global_settings WHERE key = 'restart_optout'")
                                if orow and orow['value']:
                                    skipped = {str(i) for i in (json.loads(orow['value']) or [])}
                            except Exception:
                                pass
                            channel_notifs = {}
                            for item in users:
                                if isinstance(item, dict):
                                    c_id = item.get("channel_id")
                                    u_id = item.get("user_id")
                                    if c_id and u_id and str(u_id) not in skipped:
                                        if c_id not in channel_notifs:
                                            channel_notifs[c_id] = []
                                        channel_notifs[c_id].append(u_id)
                            
                            for c_id, u_ids in channel_notifs.items():
                                try:
                                    channel = bot.get_channel(c_id)
                                    if channel:
                                        mentions = " ".join([f"<@{u}>" for u in u_ids])
                                        await channel.send(f"✅ **The bot is back online!** The restart has been completed successfully. {mentions}")
                                except Exception as e:
                                    print(f"Could not send restart notif in channel {c_id}: {e}")
                            await conn.execute("DELETE FROM global_settings WHERE key = 'restart_notifs'")
                    except Exception as e:
                        print(f"Error parsing restart_notifs JSON: {e}")
        except Exception as e:
            print(f"Error processing restart_notifs from DB: {e}")

load_dotenv()
if __name__ == "__main__":
    is_test = "--test" in sys.argv
    print("Cleaning up old temp files...")
    for f in os.listdir('.'):
        if f.startswith('temp_import_') or f.startswith('web_import_'):
            try:
                os.remove(f)
                print(f"Deleted old temp file: {f}")
            except Exception as e:
                print(f"Failed to delete {f}: {e}")

    # The panel runs `pip install -U` on every boot, which bloats the pip
    # cache under ~/.cache/pip over time (250MB disk cap). Purging is safe —
    # pip simply re-downloads if it ever needs a wheel again.
    try:
        import shutil
        _pip_cache = os.path.expanduser("~/.cache/pip")
        if os.path.isdir(_pip_cache):
            shutil.rmtree(_pip_cache, ignore_errors=True)
            print("Cleared pip cache.")
    except Exception as e:
        print(f"Failed to clear pip cache: {e}")
                
    import logging
    logging.getLogger().handlers.clear()
    
    token_env = "TEST_DISCORD_TOKEN" if is_test else "DISCORD_TOKEN"
    token = os.getenv(token_env)
    if not token:
        print(f"ERROR: {token_env} is not set in your .env file!")
        sys.exit(1)
        
    bot.is_test_bot = is_test
    bot.test_bot_process = None
        
    print(f"Starting DJ Scratch {'(TEST MODE) ' if is_test else ''}Bot...")
    try:
        # Suppress transient Discord gateway DNS failures — the bot auto-
        # reconnects fine; these stack traces are host-infrastructure noise
        # we can't fix and only clutter the console.
        class _SuppressDNSNoise(logging.Filter):
            _KEYS = (
                "name resolution",
                "getaddrinfo",
                "ClientConnectorDNSError",
                "socket.gaierror",
                "Temporary failure in name resolution",
            )

            def filter(self, record: logging.LogRecord) -> bool:
                msg = record.getMessage()
                if any(k in msg for k in self._KEYS):
                    return False
                if record.exc_info:
                    et, _, _ = record.exc_info
                    if et and any(k in et.__name__ for k in ("gaierror", "ClientConnectorDNSError")):
                        return False
                return True

        for _lg_name in (
            "discord",
            "discord.client",
            "discord.gateway",
            "discord.http",
            "discord.state",
            "aiohttp",
            "aiohttp.client",
            "aiohttp.connector",
        ):
            logging.getLogger(_lg_name).addFilter(_SuppressDNSNoise())

        bot.run(token, log_level=logging.WARNING)
    except Exception as e:
        print(f"CRITICAL: Bot crashed with unhandled exception: {e}")
        # watchdog.py updates channel status embeds via Discord REST API — no
        # bot connection needed, so it works even when GitHub Actions watchdog
        # (free tier) doesn't run reliably.
        import subprocess
        watchdog_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "watchdog.py")
        if os.path.exists(watchdog_path):
            print("Invoking watchdog script immediately to update status...")
            subprocess.run([sys.executable, watchdog_path, "--force-crash"])
        raise e