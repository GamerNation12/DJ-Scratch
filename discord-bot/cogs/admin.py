import discord
from discord.ext import commands, tasks
import os
import sys

# Temporarily hardcode or import these until we build config.py
OWNER_ID = 759433582107426816

class Log:
    RESET = '\033[0m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    CYAN = '\033[96m'
    MAGENTA = '\033[95m'

import contextlib
import io
import traceback
import textwrap

class EvalModal(discord.ui.Modal, title="Execute Python Code"):
    code_input = discord.ui.TextInput(
        label="Code",
        style=discord.TextStyle.paragraph,
        placeholder="print('Hello')\n# or\nreturn await bot.fetch_user(id)",
        required=True
    )
    
    def __init__(self, bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=False)
        code = self.code_input.value
        
        env = {
            'bot': self.bot,
            'interaction': interaction,
            'discord': discord,
            'os': os,
            'sys': sys
        }
        
        stdout = io.StringIO()
        wrapped_code = f"async def _func():\n{textwrap.indent(code, '    ')}"
        
        try:
            exec(wrapped_code, env)
            func = env['_func']
            with contextlib.redirect_stdout(stdout):
                ret = await func()
        except Exception as e:
            value = stdout.getvalue()
            tb = "".join(traceback.format_exception(type(e), e, e.__traceback__))
            return await interaction.followup.send(f"❌ **Error**\n```py\n{value}{tb}\n```"[:2000])
            
        value = stdout.getvalue()
        if ret is None:
            if value:
                await interaction.followup.send(f"✅ **Executed**\n```py\n{value}\n```"[:2000])
            else:
                await interaction.followup.send("✅ Executed successfully with no output.")
        else:
            await interaction.followup.send(f"✅ **Executed**\n```py\n{value}{ret}\n```"[:2000])

class SQLModal(discord.ui.Modal, title="Execute Raw SQL"):
    query_input = discord.ui.TextInput(
        label="SQL Query",
        style=discord.TextStyle.paragraph,
        placeholder="SELECT COUNT(*) FROM listens;",
        required=True
    )

    def __init__(self, bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=False)
        query = self.query_input.value
        
        if not getattr(self.bot, 'db_pool', None):
            return await interaction.followup.send("❌ Database not connected.")
            
        try:
            async with self.bot.db_pool.acquire() as conn:
                if query.strip().upper().startswith("SELECT") or "RETURNING" in query.upper():
                    records = await conn.fetch(query)
                    if not records:
                        return await interaction.followup.send("✅ Query executed successfully. 0 rows returned.")
                        
                    lines = []
                    for r in records[:20]:
                        lines.append(str(dict(r)))
                    
                    res_str = "\n".join(lines)
                    if len(records) > 20:
                        res_str += f"\n...and {len(records)-20} more rows."
                        
                    await interaction.followup.send(f"✅ **Result:**\n```json\n{res_str}\n```"[:2000])
                else:
                    status = await conn.execute(query)
                    await interaction.followup.send(f"✅ **Executed:** {status}")
        except Exception as e:
            await interaction.followup.send(f"❌ **Error:**\n```\n{e}\n```")

class DebugDashboardView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Execute Python", style=discord.ButtonStyle.primary, emoji="🐍")
    async def btn_python(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(EvalModal(self.bot))

    @discord.ui.button(label="Execute SQL", style=discord.ButtonStyle.primary, emoji="🗄️")
    async def btn_sql(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(SQLModal(self.bot))
        
    @discord.ui.button(label="Hot-Reload", style=discord.ButtonStyle.success, emoji="🔄")
    async def btn_reload(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=False)
        try:
            await self.bot.reload_extension("cogs.admin")
            await interaction.followup.send("✅ Hot-Reloaded `cogs.admin` successfully!")
        except Exception as e:
            await interaction.followup.send(f"❌ Error during reload:\n```py\n{e}\n```")

    @discord.ui.button(label="Fetch Last Error", style=discord.ButtonStyle.danger, emoji="📜")
    async def btn_error(self, interaction: discord.Interaction, button: discord.ui.Button):
        import src.core.events
        tb = getattr(src.core.events, 'LAST_ERROR_TRACEBACK', None)
        if not tb:
            await interaction.response.send_message("❌ No recent errors found in memory.", ephemeral=True)
            return
            
        import io
        if len(tb) > 1900:
            file = discord.File(io.BytesIO(tb.encode('utf-8')), filename="traceback.txt")
            await interaction.response.send_message("Here is the last error:", file=file, ephemeral=True)
        else:
            await interaction.response.send_message(f"Here is the last error:\n```py\n{tb}\n```", ephemeral=True)

class OwnerCommands(commands.Cog, name="Owner Commands"):
    def __init__(self, bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if ctx.command and ctx.command.name == "stats":
            return True
        if ctx.author.id == OWNER_ID:
            return True
        from src.core.database import has_command_permission
        return await has_command_permission(str(ctx.author.id), ctx.command.name)

    @commands.command(name="cancel")
    async def cancel_restart(self, ctx):
        if getattr(self.bot, 'is_restarting', False):
            self.bot.is_restarting = False
            await ctx.send("✅ **Restart cancelled.** The bot will remain online.")
            
            try:
                import discord
                from src.core.database import db_pool
                if db_pool:
                    async with db_pool.acquire() as conn:
                        row = await conn.fetchrow("SELECT value FROM global_settings WHERE key = 'bot_status'")
                        if row and row['value']:
                            await self.bot.change_presence(status=discord.Status.online, activity=discord.Activity(type=discord.ActivityType.listening, name=row['value']))
                        else:
                            await self.bot.change_presence(status=discord.Status.online, activity=None)
                else:
                    await self.bot.change_presence(status=discord.Status.online, activity=None)
                    
                status_cog = self.bot.get_cog("StatusCog")
                if status_cog:
                    await status_cog.force_update_statuses()
            except Exception as e:
                print(f"Failed to reset status on cancel: {e}")
        else:
            await ctx.send("⚠️ No restart is currently in progress.")

    @commands.command(name="sync", aliases=["sy"])
    async def sync_commands(self, ctx):
        msg = await ctx.send("Syncing slash commands globally... (This may take a moment)")
        try:
            app_id = self.bot.application_id or (await self.bot.application_info()).id
            
            # Fetch existing global commands to find any protected Entry Points (type 4)
            existing_cmds = await self.bot.http.get_global_commands(app_id)
            entry_points = [cmd for cmd in existing_cmds if cmd.get('type') == 4]
            
            # Get the payload of our bot's current commands from the tree
            local_cmds = self.bot.tree._get_all_commands(guild=None)
            payload = [c.to_dict(self.bot.tree) for c in local_cmds]
            
            # Append the protected entry point commands to the payload
            payload.extend(entry_points)
            
            # Bulk upsert the commands directly to the API
            synced_data = await self.bot.http.bulk_upsert_global_commands(app_id, payload)
            
            # Remember the payload hash so the next boot can skip re-syncing
            # unchanged commands (see on_ready auto-sync). Hash local commands
            # only (entry points excluded) to match the auto-sync hash.
            try:
                import hashlib
                import json as _json
                _local_only = [c for c in payload if c.get('type') != 4]
                _hash = hashlib.sha256(_json.dumps(_local_only, sort_keys=True, default=str).encode()).hexdigest()
                from src.core.database import db_pool as _pool
                if _pool:
                    async with _pool.acquire() as _conn:
                        await _conn.execute("INSERT INTO global_settings (key, value) VALUES ('slash_sync_hash', $1) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", _hash)
            except Exception:
                pass
            
            await msg.edit(content=f"✅ Synced {len(synced_data)} slash commands globally (including {len(entry_points)} protected Entry Points)!")
            print(f"{Log.GREEN}>>> Owner synced {len(synced_data)} slash commands.{Log.RESET}")
        except Exception as e:
            await msg.edit(content=f"❌ Sync failed: {e}")

    @commands.command(name="stats", aliases=["guilds", "servers", "st"])
    async def stats_command(self, ctx):
        msg = await ctx.send("📊 Fetching stats...")

        is_owner = ctx.author.id == OWNER_ID

        guilds = sorted(self.bot.guilds, key=lambda g: g.member_count or 0, reverse=True)
        total_servers = len(guilds)
        total_members = sum(g.member_count for g in guilds if g.member_count)

        db_size = "Unknown"
        scrobbles = 0
        users = 0
        crowns = 0

        if getattr(self.bot, 'db_pool', None):
            async with self.bot.db_pool.acquire() as conn:
                try:
                    scrobbles = await conn.fetchval("SELECT reltuples::bigint FROM pg_class WHERE relname = 'listens'")
                    users = await conn.fetchval("SELECT COUNT(*) FROM user_settings")
                    crowns = await conn.fetchval("SELECT COUNT(*) FROM server_crowns")
                    if is_owner:
                        db_size = await conn.fetchval("SELECT pg_size_pretty(pg_database_size(current_database()))")
                except Exception as e:
                    print(f"Stats DB Error: {e}")

        import psutil
        import time
        from datetime import timedelta

        cpu_usage = psutil.cpu_percent()
        ram_usage = psutil.virtual_memory().percent

        uptime_seconds = int(time.time() - psutil.Process().create_time())
        uptime_str = str(timedelta(seconds=uptime_seconds))

        try:
            ping = round(self.bot.latency * 1000)
        except Exception:
            ping = 0

        from src.core.theme import Theme

        if is_owner:
            desc_lines = []
            for idx, guild in enumerate(guilds[:10], 1):
                desc_lines.append(f"`{idx:02}.` **{guild.name}** • 👥 **{guild.member_count:,}**")

            if len(guilds) > 10:
                desc_lines.append(f"\n*...and {len(guilds) - 10} more servers.*")

            embed = discord.Embed(
                title="📊 Global System & Database Dashboard",
                color=Theme.PRIMARY
            )

            embed.add_field(name="🗄️ Database Metrics", value=f"**Scrobbles:** `{scrobbles:,}`\n**Crowns:** `{crowns:,}`\n**DB Size:** `{db_size}`", inline=True)
            embed.add_field(name="👥 User Statistics", value=f"**Users Tracked:** `{users:,}`\n**Total Servers:** `{total_servers:,}`\n**Total Reach:** `{total_members:,}`", inline=True)
            embed.add_field(name="🤖 Bot Health", value=f"**Uptime:** `{uptime_str}`\n**Ping:** `{ping}ms`\n**CPU/RAM:** `{cpu_usage}% / {ram_usage}%`", inline=True)

            embed.add_field(name="🌐 Top 10 Largest Servers", value=chr(10).join(desc_lines) if desc_lines else "None", inline=False)
        else:
            embed = discord.Embed(
                title="📊 DJ Scratch — Global Stats",
                color=Theme.PRIMARY
            )
            embed.add_field(
                name="🎵 Music Data",
                value=(
                    f"**Scrobbles Tracked:** `{scrobbles:,}`\n"
                    f"**Users Registered:** `{users:,}`\n"
                    f"**Crowns Awarded:** `{crowns:,}`"
                ),
                inline=True
            )
            embed.add_field(
                name="🌐 Reach",
                value=(
                    f"**Servers:** `{total_servers:,}`\n"
                    f"**Members Reached:** `{total_members:,}`"
                ),
                inline=True
            )
            embed.add_field(
                name="🤖 Bot Status",
                value=(
                    f"**Ping:** `{ping}ms`\n"
                    f"**Uptime:** `{uptime_str}`"
                ),
                inline=True
            )
            embed.set_footer(text="Use /login to link your Last.fm and start tracking!")

        embed.set_thumbnail(url=self.bot.user.display_avatar.url)
        await msg.edit(content=None, embed=embed)

    @commands.command(name="disk", aliases=["du", "storage"])
    async def disk_usage_command(self, ctx):
        """Owner-only: show container disk usage broken down by top-level dir."""
        if ctx.author.id != OWNER_ID:
            return await ctx.send("❌ Owner only.")
        import shutil
        msg = await ctx.send("📊 Measuring disk usage...")
        try:
            def _dir_size(path, budget=40000):
                total = 0
                seen = 0
                for root, _dirs, files in os.walk(path):
                    for f in files:
                        try:
                            total += os.path.getsize(os.path.join(root, f))
                        except OSError:
                            pass
                        seen += 1
                        if seen > budget:
                            return total, True
                return total, False

            lines = []
            try:
                du = shutil.disk_usage('.')
                lines.append(f"**Disk:** `{du.used / 1024 / 1024:.1f} MiB` used / `{du.total / 1024 / 1024:.1f} MiB` total (`{du.free / 1024 / 1024:.1f} MiB` free)")
            except Exception:
                pass
            entries = []
            for entry in os.scandir('.'):
                try:
                    if entry.is_dir(follow_symlinks=False):
                        size, _trunc = _dir_size(entry.path)
                        entries.append((size, entry.name + "/"))
                    else:
                        entries.append((entry.stat().st_size, entry.name))
                except OSError:
                    pass
            entries.sort(reverse=True)
            for size, name in entries[:15]:
                lines.append(f"`{size / 1024 / 1024:7.1f} MiB`  {name}")
            try:
                pip_cache = os.path.expanduser("~/.cache/pip")
                if os.path.isdir(pip_cache):
                    size, _trunc = _dir_size(pip_cache)
                    lines.append(f"\nPip cache (`~/.cache/pip`): `{size / 1024 / 1024:.1f} MiB` — clear with `,cleancache`")
            except Exception:
                pass
            await msg.edit(content="\n".join(lines)[:1900])
        except Exception as e:
            await msg.edit(content=f"❌ Failed to measure disk: {e}")

    @commands.command(name="cleancache", aliases=["ccache", "purgepip"])
    async def clean_cache_command(self, ctx):
        """Owner-only: purge pip cache + stale temp files to free disk."""
        if ctx.author.id != OWNER_ID:
            return await ctx.send("❌ Owner only.")
        import shutil
        freed = 0
        notes = []
        for target in (os.path.expanduser("~/.cache/pip"),):
            try:
                if os.path.isdir(target):
                    size = sum(os.path.getsize(os.path.join(r, f)) for r, _d, fs in os.walk(target) for f in fs)
                    shutil.rmtree(target, ignore_errors=True)
                    freed += size
                    notes.append(f"pip cache (`{size / 1024 / 1024:.1f} MiB`)")
            except Exception as e:
                notes.append(f"pip cache failed: {e}")
        for f in os.listdir('.'):
            if f.startswith('temp_import_') or f.startswith('web_import_'):
                try:
                    freed += os.path.getsize(f)
                    os.remove(f)
                    notes.append(f"`{f}`")
                except Exception:
                    pass
        await ctx.send(f"🧹 Freed `{freed / 1024 / 1024:.1f} MiB`: " + (", ".join(notes) if notes else "nothing to clean."))

    @commands.command(name="cleanduplicates", aliases=["cdp", "cleand"])
    async def clean_duplicates_command(self, ctx):
        msg = await ctx.send("🧹 Scanning database for bugged duplicates (Account Data & overlapping timestamps)...")
        try:
            if not getattr(self.bot, 'db_pool', None):
                await msg.edit(content="❌ Database is currently offline.")
                return
                
            async with self.bot.db_pool.acquire() as conn:
                result = await conn.execute("""
                    DELETE FROM listens a USING listens b
                    WHERE a.user_id = b.user_id 
                      AND a.track_id = b.track_id
                      AND a.ctid > b.ctid 
                      AND a.played_at >= b.played_at - interval '2 minutes' 
                      AND a.played_at <= b.played_at + interval '2 minutes'
                """)
                deleted_count = result.split()[-1] if isinstance(result, str) and result.startswith("DELETE") else "unknown number of"
                
            await msg.edit(content=f"✅ Successfully deleted **{deleted_count}** time-window overlapping duplicate entries!")
            print(f"{Log.GREEN}>>> Owner cleared {deleted_count} time-window duplicates.{Log.RESET}")
        except Exception as e:
            await msg.edit(content=f"❌ Failed to clean duplicates: {e}")

    @commands.command(name="testautorestart", aliases=["tar"])
    async def test_auto_restart(self, ctx):
        await ctx.send("🔄 Simulating high RAM usage. Auto-restarting bot...")
        print(f"{Log.RED}>>> CRITICAL: System RAM usage is at 99.9%. Auto-restarting bot... (SIMULATION){Log.RESET}")
        try:
            await ctx.author.send(f"🚨 **CRITICAL ALERT:** System RAM usage reached **99.9%**.\\nThe bot is now auto-restarting to prevent a crash. *(Simulation)*")
        except Exception as e:
            pass
        if getattr(self.bot, 'session', None):
            await self.bot.session.close()
        await self.bot.close()
        os._exit(0)

    @commands.command(name="testscrobble", hidden=True)
    @commands.is_owner()
    async def testscrobble(self, ctx, artist: str, track: str):
        from src.utils.api import scrobble_bot_track
        await ctx.send(f"Testing scrobble: {artist} - {track}")
        try:
            res = await scrobble_bot_track(self.bot.session, artist, track)
            await ctx.send(f"Result: {res}")
        except Exception as e:
            await ctx.send(f"Error: {e}")

    @commands.command(name="wipedata", aliases=["wd", "wipe"])
    async def wipe_data(self, ctx):
        msg = await ctx.send("🧨 Wiping ALL imported data from the database. This cannot be undone...")
        try:
            from src.core.database import db_pool
            import json
            import os
            
            if not db_pool:
                await msg.edit(content="❌ Database is currently offline.")
                return
            
            async with db_pool.acquire() as conn:
                await conn.execute("TRUNCATE TABLE listens, tracks CASCADE;")
                await conn.execute("TRUNCATE TABLE imported_users;")
                
                await conn.execute("TRUNCATE TABLE user_settings;")
            await msg.edit(content="✅ Successfully wiped ALL data (listens, users, settings). Rebuild from the ground up!")
            print(f"{Log.RED}>>> Owner executed global wipe of all tables.{Log.RESET}")
        except Exception as e:
            await msg.edit(content=f"❌ Failed to wipe data: {e}")

    @commands.command(name="restart", aliases=["rs"])
    async def restart_bot(self, ctx):
        await ctx.send("🔄 Restarting bot in 1 minute...")
        print(f"{Log.RED}>>> Restart triggered by owner. Exiting process in 1 minute...{Log.RESET}")
        
        # Change presence to warn users across servers
        try:
            import time
            self.bot.is_restarting = time.time() + 60
            self.bot.restart_reason = "Manual restart by Developer"
            status_cog = self.bot.get_cog("StatusCog")
            if status_cog:
                await status_cog.force_update_statuses()
            await self.bot.change_presence(
                status=discord.Status.do_not_disturb, 
                activity=discord.Game(name="Restarting in 1 min...")
            )
        except Exception:
            pass
            
        try:
            await ctx.author.send("🔄 **Manual Restart Initiated**\\nThe bot is now restarting via the `.restart` command in 1 minute.")
        except Exception:
            pass
            
        import asyncio
        for _ in range(60):
            if not getattr(self.bot, 'is_restarting', False):
                # If it's cancelled, we don't need to exit. The cancel command handles status resets.
                return
            await asyncio.sleep(1)
        
        # Bounded shutdown: bot.close() can hang, leaving the old session
        # lingering with a stale "Restarting..." presence.
        print(f"{Log.RED}>>> Restart countdown finished, shutting down...{Log.RESET}")
        try:
            if getattr(self.bot, 'session', None):
                await self.bot.session.close()
            await asyncio.wait_for(self.bot.close(), timeout=10)
        except Exception as e:
            print(f"Shutdown error (forcing exit anyway): {e}")
        finally:
            os._exit(0)


    @commands.command(name="resetcd", aliases=["rcd"])
    async def resetcd(self, ctx):
        from src.core.database import db_pool
        from datetime import datetime, timedelta
        if db_pool:
            past_dt = datetime.utcnow() - timedelta(hours=1)
            async with db_pool.acquire() as conn:
                await conn.execute("INSERT INTO global_settings (key, value) VALUES ('avatar_cooldown', $1) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", past_dt.isoformat())
            await ctx.send("✅ Avatar cooldown has been bypassed.")
        else:
            await ctx.send("❌ Database not connected.")


    @commands.command(name="crashstatus", aliases=["crash", "crashtest"])
    @commands.is_owner()
    async def crashstatus(self, ctx):
        """Test crash-status path: sets offline presence + updates channel status embeds via watchdog."""
        msg = await ctx.send("🔴 Testing crash-status path…")
        try:
            await self.bot.change_presence(activity=discord.Activity(
                type=discord.ActivityType.listening,
                name="Bot crashed — restarting…",
            ))
            script = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts", "watchdog.py")
            import subprocess
            subprocess.run([sys.executable, script, "--force-crash"], capture_output=True)
            await self.bot.change_presence(activity=discord.Game(name="Back online — loading..."))
            import asyncio
            await asyncio.sleep(1)
            from src.core.database import db_pool as _pool
            if _pool:
                try:
                    async with _pool.acquire() as _conn:
                        row = await _conn.fetchrow("SELECT value FROM global_settings WHERE key = 'bot_status'")
                        if row and row['value']:
                            await self.bot.change_presence(activity=discord.Activity(type=discord.ActivityType.listening, name=row['value']))
                        else:
                            await self.bot.change_presence(activity=discord.Game(name="Use .crashstatus test"))
                except Exception:
                    pass
            await msg.edit(content="✅ Crash-status test complete: presence set to offline + channel embeds updated via watchdog.")
        except Exception as e:
            await msg.edit(content=f"❌ Test failed: {e}")


    @commands.command(name="inactive_users", aliases=["iu"])
    async def inactive_users(self, ctx, *, days_input: str = "60"):
        from src.core.database import db_pool
        from datetime import datetime, timedelta, timezone
        import re
        
        match = re.search(r'\d+', days_input)
        days = int(match.group()) if match else 60
        
        if not db_pool:
            return await ctx.send("❌ Database not connected.")
            
        async with db_pool.acquire() as conn:
            total_users = await conn.fetchval("SELECT COUNT(*) FROM user_settings")
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            
            active_users = await conn.fetchval(
                "SELECT COUNT(*) FROM user_settings WHERE last_active >= $1", 
                cutoff
            )
            
            inactive_users = total_users - active_users
            
            embed = discord.Embed(title="📊 Bot User Activity", color=discord.Color.blue())
            embed.add_field(name="Total Registered Users", value=f"{total_users:,}", inline=False)
            embed.add_field(name=f"Active (Last {days} days)", value=f"{active_users:,}", inline=True)
            embed.add_field(name=f"Inactive (> {days} days)", value=f"{inactive_users:,}", inline=True)
            
            oldest = await conn.fetch(
                "SELECT user_id, last_active FROM user_settings WHERE last_active < $1 OR last_active IS NULL ORDER BY last_active ASC NULLS FIRST LIMIT 5",
                cutoff
            )
            
            if oldest:
                oldest_str = ""
                for row in oldest:
                    uid = row['user_id']
                    la = row['last_active']
                    if la:
                        oldest_str += f"<@{uid}> (Last active: <t:{int(la.timestamp())}:R>)\n"
                    else:
                        oldest_str += f"<@{uid}> (Never tracked)\n"
                embed.add_field(name="Sample Inactive Users", value=oldest_str, inline=False)
                
            await ctx.send(embed=embed)

    @commands.command(name="simulate_inactive")
    async def simulate_inactive(self, ctx, days: int = 54):
        """Sets your own account's inactivity timestamp back to test the purge system."""
        from src.core.database import db_pool
        from datetime import datetime, timedelta, timezone
        if not db_pool:
            return await ctx.send("❌ Database not connected.")
            
        async with db_pool.acquire() as conn:
            past_dt = datetime.now(timezone.utc) - timedelta(days=days)
            await conn.execute("UPDATE user_settings SET last_active = $1, purge_warning_sent = FALSE WHERE user_id = $2", past_dt, str(ctx.author.id))
            await ctx.send(f"✅ Your `last_active` timestamp has been manually set to **{days} days ago** (and warning flag reset)!\n\n**To test the DM warning:** Run `,trigger_purge`.\n**To test account deletion:** Run `,simulate_inactive 61` and then `,trigger_purge`.")

    @commands.command(name="trigger_purge")
    async def trigger_purge(self, ctx):
        """Manually forces the automated purge loop to run instantly."""
        from src.core.events import run_inactive_purge
        msg = await ctx.send("⏳ Forcing the background purge task to run right now...")
        await run_inactive_purge()
        await msg.edit(content="✅ Purge task finished running! Check your DMs (if you were in the 53-60 day range) or the terminal for deletion logs.")

    @commands.command(name="debug", aliases=["db"])
    async def debug_cmd(self, ctx):
        embed = discord.Embed(
            title="🛠️ Interactive Debug Dashboard",
            description="Welcome to the Debug Hub! Use the buttons below to evaluate code, query the database, or fetch error tracebacks live.",
            color=discord.Color.gold(),
            timestamp=discord.utils.utcnow()
        )
        embed.set_footer(text="Owner Only Tools")
        await ctx.send(embed=embed, view=DebugDashboardView(self.bot))

    @commands.command(name="updatetest", aliases=["ut"])
    async def update_test_bot(self, ctx):
        if getattr(self.bot, 'is_test_bot', False):
            await ctx.send("❌ This command can only be run from the main bot.")
            return
            
        msg = await ctx.send("🔄 Pulling latest code from GitHub for the Beta Bot...")
        import subprocess
        try:
            result = subprocess.run(["git", "pull"], cwd="..", capture_output=True, text=True, check=True)
            output = result.stdout
        except subprocess.CalledProcessError as e:
            await msg.edit(content=f"❌ `git pull` failed:\n```\n{e.stderr}\n```")
            return
            
        if getattr(self.bot, 'test_bot_process', None) and self.bot.test_bot_process.poll() is None:
            self.bot.test_bot_process.terminate()
            self.bot.test_bot_process = None
            
        import sys
        self.bot.test_bot_process = subprocess.Popen([sys.executable, "main.py", "--test"])
        
        output_trim = output if len(output) < 1500 else output[:1500] + "... (truncated)"
        await msg.edit(content=f"✅ Beta Bot updated and restarted successfully!\n```\n{output_trim}\n```")

async def setup(bot):
    await bot.add_cog(OwnerCommands(bot))

