import discord
from discord.ext import commands, tasks
import json
import os
import sys
import subprocess
from discord import app_commands
from ..core.events import Log

from src.core.database import format_name


IPC_CHANNEL_ID = 1517288950522187947

class AdminIPC(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.last_log_id = None
        self.push_stats.start()
        self.poll_website_logs.start()

    def cog_unload(self):
        self.push_stats.cancel()
        self.poll_website_logs.cancel()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.channel.id != IPC_CHANNEL_ID:
            return
            
        if not message.content.startswith("[WEBSITE]"):
            return
            
        action_payload = message.content[9:].strip()
        print(f"{Log.CYAN}>>> [WEBSITE] Received action via Discord: {action_payload}{Log.RESET}")
        
        if action_payload == "RESTART_BOT":
            await message.add_reaction("✅")
            print(f"{Log.CYAN}>>> [WEBSITE] Restarting bot (GitHub/Web request) in 1 minute...{Log.RESET}")
            
            try:
                import time
                self.bot.is_restarting = time.time() + 60
                self.bot.restart_reason = "Website requested restart"
                status_cog = self.bot.get_cog("StatusCog")
                if status_cog:
                    await status_cog.force_update_statuses()
                await self.bot.change_presence(
                    status=discord.Status.do_not_disturb, 
                    activity=discord.Game(name="Restarting in 1 min...")
                )
            except Exception:
                pass
                
            import asyncio
            await asyncio.sleep(60)
            
            if getattr(self.bot, 'session', None):
                await self.bot.session.close()
            await self.bot.close()
            os._exit(0)
            
        elif action_payload == "SYNC_COMMANDS":
            try:
                synced = await self.bot.tree.sync()
                print(f"Synced {len(synced)} commands via WEBSITE!")
                await message.add_reaction("✅")
            except Exception as e:
                print(f"Sync failed: {e}")
                await message.add_reaction("❌")
                
        elif action_payload == "CLEAR_DUPLICATES":
            await message.add_reaction("✅")
            print(f"{Log.CYAN}>>> [WEBSITE] Cleared duplicates (dummy).{Log.RESET}")
            
        elif action_payload.startswith("SET_GLOBAL_UPDATE|"):
            parts = action_payload.split("|", 2)
            if len(parts) == 3:
                version = parts[1]
                msg_content = parts[2]
                # Defensive cap: embeds allow 1024 (field) / 4096 (description).
                if len(msg_content) > 4000:
                    cut = msg_content[:4000]
                    lb = cut.rfind("\n")
                    msg_content = (cut[:lb] if lb > 2000 else cut).rstrip() + "…"
                from ..core.events import CACHED_GLOBAL_UPDATE_VERSION, CACHED_GLOBAL_UPDATE_MESSAGE
                import src.core.events as events_module
                events_module.CACHED_GLOBAL_UPDATE_VERSION = version
                events_module.CACHED_GLOBAL_UPDATE_MESSAGE = msg_content
                print(f"{Log.CYAN}>>> [WEBSITE] Global update cache updated to {version}{Log.RESET}")
                await message.add_reaction("✅")
            else:
                await message.add_reaction("❌")
                
        elif action_payload.startswith("PERMISSION_GRANT|"):
            parts = action_payload.split("|", 3)
            if len(parts) >= 3:
                user_id = int(parts[1])
                command_name = parts[2]
                duration_str = parts[3] if len(parts) == 4 else "permanent"
                
                duration_map = {
                    "1h": "1 hour",
                    "1d": "1 day",
                    "1w": "1 week",
                    "1m": "1 month",
                    "permanent": "permanently"
                }
                duration = parts[3] if len(parts) == 4 else "permanent"
                
                try:
                    user = await self.bot.fetch_user(user_id)
                    if user:
                        if duration == "permanent":
                            msg = f"✅ **Permission Granted!**\nYou have been granted access to use the `.{command_name}` command by an administrator. This permission does not expire."
                        else:
                            msg = f"✅ **Permission Granted!**\nYou have been granted access to use the `.{command_name}` command by an administrator. Your access will expire in {duration}."
                        await user.send(msg)
                        await message.add_reaction("✅")
                except Exception as e:
                    print(f"Failed to DM user {user_id} for permission grant: {e}")
                    await message.add_reaction("⚠️")

        elif action_payload.startswith("PERMISSION_REVOKE|"):
            parts = action_payload.split("|", 2)
            if len(parts) == 3:
                user_id = int(parts[1])
                command_name = parts[2]
                try:
                    user = await self.bot.fetch_user(user_id)
                    if user:
                        await user.send(f"❌ **Permission Revoked!**\nYour access to use the `.{command_name}` command has been revoked.")
                        await message.add_reaction("✅")
                except Exception as e:
                    print(f"Failed to DM user {user_id} for permission revoke: {e}")
                    await message.add_reaction("⚠️")

    @app_commands.command(name="testbot", description="Turn the test bot on or off (Owner Only)")
    @app_commands.choices(action=[
        app_commands.Choice(name="On", value="on"),
        app_commands.Choice(name="Off", value="off")
    ])
    async def testbot_cmd(self, interaction: discord.Interaction, action: str):
        from src.core.config import OWNER_ID
        if interaction.user.id != OWNER_ID:
            await interaction.response.send_message("❌ You are not the owner of this bot.", ephemeral=True)
            return

        if getattr(self.bot, 'is_test_bot', False):
            await interaction.response.send_message("❌ This command can only be run on the main bot.", ephemeral=True)
            return

        if action == "on":
            if getattr(self.bot, 'test_bot_process', None) and self.bot.test_bot_process.poll() is None:
                await interaction.response.send_message("⚠️ The test bot is already running!", ephemeral=True)
                return
                
            if not os.getenv("TEST_DISCORD_TOKEN"):
                await interaction.response.send_message("❌ `TEST_DISCORD_TOKEN` is not set in `.env`!", ephemeral=True)
                return
                
            self.bot.test_bot_process = subprocess.Popen([sys.executable, "main.py", "--test"])
            await interaction.response.send_message("✅ Started the test bot in the background!")
            
        elif action == "off":
            if not getattr(self.bot, 'test_bot_process', None) or self.bot.test_bot_process.poll() is not None:
                await interaction.response.send_message("⚠️ The test bot is not currently running.", ephemeral=True)
                return
                
            self.bot.test_bot_process.terminate()
            self.bot.test_bot_process = None
            await interaction.response.send_message("✅ Terminated the test bot!")

    @tasks.loop(minutes=30)
    async def push_stats(self):
        global db_pool
        from ..core.events import db_pool
        if not db_pool:
            return
            
        try:
            servers = []
            for g in self.bot.guilds:
                servers.append({
                    "name": g.name,
                    "member_count": g.member_count,
                    "icon": g.icon.url if g.icon else None
                })
                
            bot_stats = {
                "server_count": len(self.bot.guilds),
                "member_count": sum(g.member_count for g in self.bot.guilds if g.member_count),
                "servers": sorted(servers, key=lambda x: x['member_count'], reverse=True)
            }
            
            async with db_pool.acquire() as conn:
                await conn.execute(
                    "INSERT INTO global_settings (key, value) VALUES ('bot_stats', $1) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                    json.dumps(bot_stats)
                )
        except Exception as e:
            print(f"[IPC] Stats push error: {e}")

    @push_stats.before_loop
    async def before_push_stats(self):
        await self.bot.wait_until_ready()

    @tasks.loop(seconds=15)
    async def poll_website_logs(self):
        global db_pool
        from ..core.events import db_pool, log_to_channel
        if not db_pool:
            return
            
        try:
            async with db_pool.acquire() as conn:
                if self.last_log_id is None:
                    # On first run, just get the max ID so we don't spam old logs
                    row = await conn.fetchrow("SELECT MAX(id) FROM website_logs")
                    self.last_log_id = row[0] if row and row[0] else 0
                    return
                
                rows = await conn.fetch("SELECT id, user_id, username, action, details, timestamp FROM website_logs WHERE id > $1 ORDER BY id ASC", self.last_log_id)
                for row in rows:
                    log_id = row['id']
                    self.last_log_id = max(self.last_log_id, log_id)
                    
                    import datetime
                    ts = row['timestamp']
                    if ts and ts.tzinfo is None:
                        ts = ts.replace(tzinfo=datetime.timezone.utc)
                    
                    embed = discord.Embed(
                        title="🌐 Website Activity",
                        color=discord.Color.blue(),
                        timestamp=ts
                    )
                    
                    user_id = str(row['user_id'])
                    username = str(row['username']) if row['username'] else user_id
                    
                    if username == user_id:
                        user_val = f"<@{user_id}> (`{user_id}`)"
                    else:
                        user_val = f"{username} - <@{user_id}> (`{user_id}`)"
                        
                    embed.add_field(name="User", value=user_val, inline=False)
                    embed.add_field(name="Action", value=f"**{row['action']}**", inline=False)
                    embed.add_field(name="Details", value=row['details'] or "None", inline=False)
                    
                    await log_to_channel("website-log", embed)

                # Referral rewards: friends who clicked a ?ref= link and have
                # since linked Last.fm earn badges for BOTH sides (self-healing
                # sweep — unlinked friends are retried on later polls).
                try:
                    from src.core.database import process_pending_referrals, REFERRAL_BADGES
                    for sharer_id, friend_id, friend_new, sharer_new in await process_pending_referrals():
                        try:
                            if friend_new:
                                fnames = ", ".join(f"{REFERRAL_BADGES[b][0]} {REFERRAL_BADGES[b][1]}" for b in friend_new)
                                try:
                                    friend_u = await self.bot.fetch_user(int(friend_id))
                                    if friend_u:
                                        await friend_u.send(f"💫 You earned {fnames} for joining DJ Scratch through a friend's invite link!")
                                except Exception:
                                    pass
                            if sharer_new:
                                snames = ", ".join(f"{REFERRAL_BADGES[b][0]} {REFERRAL_BADGES[b][1]}" for b in sharer_new)
                                try:
                                    sharer_u = await self.bot.fetch_user(int(sharer_id))
                                    if sharer_u:
                                        await sharer_u.send(f"🎉 A friend joined through your invite link! You earned {snames}.")
                                except Exception:
                                    pass
                            info = discord.Embed(
                                title="🎁 Referral Completed",
                                description=f"<@{sharer_id}> invited <@{friend_id}> (`{sharer_id}` → `{friend_id}`)",
                                color=discord.Color.gold(),
                            )
                            if friend_new or sharer_new:
                                info.add_field(
                                    name="Badges",
                                    value=" • ".join(
                                        [f"<@{friend_id}>: {', '.join(friend_new)}" if friend_new else "",
                                         f"<@{sharer_id}>: {', '.join(sharer_new)}" if sharer_new else ""]
                                    ) or "—",
                                    inline=False,
                                )
                            await log_to_channel("website-log", info)
                        except Exception:
                            pass
                except Exception as e:
                    print(f"[IPC] Referral sweep error: {e}")
                    
        except Exception as e:
            print(f"[IPC] Website logs poll error: {e}")

    @poll_website_logs.before_loop
    async def before_poll_website_logs(self):
        await self.bot.wait_until_ready()

    @app_commands.command(name="crashstatus", description="[OWNER] Test crash-status path: sets offline presence + updates channel status embeds via watchdog")
    @app_commands.allowed_installs(guilds=True, users=True)
    @app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
    async def crashstatus(self, interaction: discord.Interaction):
        if not await self.bot.is_owner(interaction.user):
            await interaction.response.send_message("❌ Owner only.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        try:
            await self.bot.change_presence(activity=discord.Activity(
                type=discord.ActivityType.listening,
                name="Bot crashed — restarting…",
            ))
            script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "watchdog.py")
            import subprocess
            subprocess.run([sys.executable, script, "--force-crash"], capture_output=True)
            await self.bot.change_presence(activity=discord.Game(name="Back online — loading..."))
            import asyncio
            await asyncio.sleep(1)
            from .database import db_pool as _pool
            if _pool:
                try:
                    async with _pool.acquire() as _conn:
                        row = await _conn.fetchrow("SELECT value FROM global_settings WHERE key = 'bot_status'")
                        if row and row['value']:
                            await self.bot.change_presence(activity=discord.Activity(type=discord.ActivityType.listening, name=row['value']))
                        else:
                            await self.bot.change_presence(activity=discord.Game(name="Use /crashstatus test"))
                except Exception:
                    pass
            await interaction.followup.send("✅ Crash-status test complete: presence set to offline + channel embeds updated via watchdog.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"❌ Test failed: {e}", ephemeral=True)

async def setup(bot):
    await bot.add_cog(AdminIPC(bot))