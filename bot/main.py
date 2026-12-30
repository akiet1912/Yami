import asyncio
import os
import re
import time
import random
import socket
from urllib.parse import urlsplit, urlunsplit
from collections import defaultdict, deque
from datetime import timedelta

import asyncpg
import discord
from discord.ext import commands, tasks
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
PREFIX = "."

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.message_content = True

bot = commands.Bot(
    command_prefix=commands.when_mentioned_or(PREFIX),
    intents=intents,
    help_command=None
)
bot.db = None

spam_cache = defaultdict(deque)
caps_cache = defaultdict(deque)
xp_cooldown = {}
SCHEMA = """
CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id BIGINT PRIMARY KEY,
    guild_name TEXT NOT NULL DEFAULT '',
    welcome_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    logging_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    anti_spam_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    anti_link_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    anti_caps_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    auto_role_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    leveling_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    ticket_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    ticket_panel_channel_id BIGINT,
    ticket_category_id BIGINT,
    ticket_log_channel_id BIGINT,
    ticket_support_role_id BIGINT,
    ticket_max_open INTEGER NOT NULL DEFAULT 1,
    ticket_name_prefix TEXT NOT NULL DEFAULT 'ticket',
    ticket_greeting TEXT NOT NULL DEFAULT 'Xin chào! Hãy mô tả vấn đề của bạn, đội ngũ hỗ trợ sẽ phản hồi sớm nhất.',
    ticket_panel_title TEXT NOT NULL DEFAULT 'Support',
    ticket_panel_description TEXT NOT NULL DEFAULT 'Nếu bạn cần yêu cầu role hoặc hỗ trợ chung, hãy mở ticket để liên hệ đội ngũ hỗ trợ.',
    ticket_button_label TEXT NOT NULL DEFAULT 'Ticket',
    ticket_button_emoji TEXT NOT NULL DEFAULT '📩',
    ticket_panel_color TEXT NOT NULL DEFAULT '#B026FF',
    giveaway_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    events_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    event_winner_role_id BIGINT,
    giveaway_winner_role_id BIGINT,
    welcome_channel_id BIGINT,
    log_channel_id BIGINT,
    auto_role_id BIGINT,
    spam_limit INTEGER NOT NULL DEFAULT 6,
    spam_window INTEGER NOT NULL DEFAULT 5,
    spam_timeout INTEGER NOT NULL DEFAULT 60,
    caps_percent INTEGER NOT NULL DEFAULT 75,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS moderation_warnings (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    moderator_id BIGINT NOT NULL,
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS giveaways (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    message_id BIGINT NOT NULL UNIQUE,
    host_id BIGINT NOT NULL,
    prize TEXT NOT NULL,
    winner_count INTEGER NOT NULL DEFAULT 1,
    ends_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'active',
    winner_ids BIGINT[] NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS events (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    message_id BIGINT NOT NULL UNIQUE,
    host_id BIGINT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    participant_ids BIGINT[] NOT NULL DEFAULT '{}',
    winner_ids BIGINT[] NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS event_participants (
    event_id BIGINT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL,
    joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(event_id,user_id)
);
CREATE TABLE IF NOT EXISTS timed_role_grants (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    role_id BIGINT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    source TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, user_id, role_id)
);
CREATE TABLE IF NOT EXISTS member_xp (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    xp INTEGER NOT NULL DEFAULT 0,
    level INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
"""

async def ensure_schema():
    async with bot.db.acquire() as conn:
        await conn.execute(SCHEMA)
        # Safe migrations for databases created by the previous starter ZIP.
        migrations = [
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS anti_link_enabled BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS anti_caps_enabled BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS auto_role_enabled BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS auto_role_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS spam_limit INTEGER NOT NULL DEFAULT 6",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS spam_window INTEGER NOT NULL DEFAULT 5",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS spam_timeout INTEGER NOT NULL DEFAULT 60",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS caps_percent INTEGER NOT NULL DEFAULT 75",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS giveaway_enabled BOOLEAN NOT NULL DEFAULT FALSE",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS events_enabled BOOLEAN NOT NULL DEFAULT TRUE",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS event_winner_role_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS giveaway_winner_role_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_panel_channel_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_category_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_log_channel_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_support_role_id BIGINT",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_max_open INTEGER NOT NULL DEFAULT 1",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_name_prefix TEXT NOT NULL DEFAULT 'ticket'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_greeting TEXT NOT NULL DEFAULT 'Xin chào! Hãy mô tả vấn đề của bạn, đội ngũ hỗ trợ sẽ phản hồi sớm nhất.'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_panel_title TEXT NOT NULL DEFAULT 'Support'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_panel_description TEXT NOT NULL DEFAULT 'Nếu bạn cần yêu cầu role hoặc hỗ trợ chung, hãy mở ticket để liên hệ đội ngũ hỗ trợ.'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_button_label TEXT NOT NULL DEFAULT 'Ticket'",
            "UPDATE guild_settings SET ticket_button_label = 'Ticket' WHERE ticket_button_label = 'Inquire'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_button_emoji TEXT NOT NULL DEFAULT '📩'",
            "ALTER TABLE guild_settings ADD COLUMN IF NOT EXISTS ticket_panel_color TEXT NOT NULL DEFAULT '#B026FF'",
        ]
        for statement in migrations:
            await conn.execute(statement)

async def settings_for(guild_id):
    if not bot.db:
        return None
    return await bot.db.fetchrow(
        "SELECT * FROM guild_settings WHERE guild_id=$1", guild_id
    )

async def log_event(guild, content):
    settings = await settings_for(guild.id)
    if not settings or not settings["logging_enabled"] or not settings["log_channel_id"]:
        return
    channel = guild.get_channel(settings["log_channel_id"])
    if channel:
        try:
            await channel.send(content[:1900])
        except discord.HTTPException:
            pass

def is_staff(member):
    return member.guild_permissions.manage_messages or member.guild_permissions.administrator

@bot.event
async def on_ready():
    print(f"Yami online: {bot.user} ({bot.user.id})")
    print(f"Prefix: {PREFIX}")
    print(f"Database: {'connected' if bot.db else 'not configured'}")
    if not giveaway_scheduler.is_running():
        giveaway_scheduler.start()
    if not role_expiry_scheduler.is_running():
        role_expiry_scheduler.start()
    # Re-register persistent buttons after every restart.
    if bot.db:
        rows = await bot.db.fetch("SELECT id FROM events WHERE status='open'")
        for row in rows:
            bot.add_view(EventView(row["id"]))

@bot.event
async def on_message(message):
    if message.author.bot or not message.guild:
        return

    settings = await settings_for(message.guild.id)
    if settings and not is_staff(message.author):
        now = time.monotonic()
        key = (message.guild.id, message.author.id)

        if settings["anti_spam_enabled"]:
            queue = spam_cache[key]
            queue.append(now)
            window = max(2, min(int(settings["spam_window"]), 30))
            while queue and now - queue[0] > window:
                queue.popleft()
            limit = max(3, min(int(settings["spam_limit"]), 20))
            if len(queue) >= limit:
                queue.clear()
                duration = max(10, min(int(settings["spam_timeout"]), 10080))
                try:
                    await message.author.timeout(
                        discord.utils.utcnow() + timedelta(seconds=duration),
                        reason="Yami AutoMod: spam"
                    )
                    try:
                        await message.delete()
                    except discord.HTTPException:
                        pass
                    await log_event(
                        message.guild,
                        f"🛡️ **Anti-Spam**: {message.author.mention} bị timeout {duration} giây tại {message.channel.mention}."
                    )
                    await message.channel.send(
                        f"{message.author.mention} đã bị timeout do gửi tin nhắn quá nhanh.",
                        delete_after=8
                    )
                except discord.Forbidden:
                    await message.channel.send(
                        "Yami phát hiện spam nhưng thiếu quyền Timeout Members.",
                        delete_after=8
                    )
                return

        if settings["anti_link_enabled"]:
            if re.search(r"(https?://|www\.|discord\.gg/)", message.content, re.I):
                try:
                    await message.delete()
                    await message.channel.send(
                        f"{message.author.mention} tin nhắn chứa liên kết đã bị gỡ.",
                        delete_after=6
                    )
                    await log_event(
                        message.guild,
                        f"🔗 **Anti-Link**: đã gỡ liên kết của {message.author.mention} tại {message.channel.mention}."
                    )
                except discord.Forbidden:
                    pass
                return

        if settings["anti_caps_enabled"]:
            letters = [c for c in message.content if c.isalpha()]
            if len(letters) >= 10:
                upper = sum(1 for c in letters if c.isupper())
                percent = int(upper * 100 / len(letters))
                if percent >= max(50, min(int(settings["caps_percent"]), 100)):
                    try:
                        await message.delete()
                        await message.channel.send(
                            f"{message.author.mention} vui lòng hạn chế viết HOA toàn bộ tin nhắn.",
                            delete_after=6
                        )
                    except discord.Forbidden:
                        pass
                    return

    if settings and settings["leveling_enabled"] and bot.db:
        now = time.monotonic()
        key = (message.guild.id, message.author.id)
        if now - xp_cooldown.get(key, 0) >= 60:
            xp_cooldown[key] = now
            row = await bot.db.fetchrow(
                """INSERT INTO member_xp(guild_id,user_id,xp,level)
                   VALUES($1,$2,10,0)
                   ON CONFLICT(guild_id,user_id)
                   DO UPDATE SET xp=member_xp.xp+10
                   RETURNING xp, level""",
                message.guild.id, message.author.id
            )
            new_level = int((row["xp"] // 100) ** 0.5)
            if new_level > row["level"]:
                await bot.db.execute(
                    "UPDATE member_xp SET level=$1 WHERE guild_id=$2 AND user_id=$3",
                    new_level, message.guild.id, message.author.id
                )
                await message.channel.send(
                    f"🎉 {message.author.mention} đã lên cấp **{new_level}**!"
                )

    await bot.process_commands(message)

@bot.event
async def on_member_join(member):
    settings = await settings_for(member.guild.id)
    if not settings:
        return
    if settings["auto_role_enabled"] and settings["auto_role_id"]:
        role = member.guild.get_role(settings["auto_role_id"])
        if role:
            try:
                await member.add_roles(role, reason="Yami Auto Role")
            except discord.Forbidden:
                pass
    if settings["welcome_enabled"]:
        channel_id = settings["welcome_channel_id"]
        channel = member.guild.get_channel(channel_id) if channel_id else member.guild.system_channel
        if channel:
            embed = discord.Embed(
                title="Chào mừng đến với máy chủ!",
                description=f"Xin chào {member.mention}, chúc bạn có khoảng thời gian vui vẻ tại **{member.guild.name}**!",
                color=discord.Color.blurple()
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            await channel.send(embed=embed)
    await log_event(member.guild, f"📥 {member.mention} đã tham gia máy chủ.")

@bot.event
async def on_member_remove(member):
    await log_event(member.guild, f"📤 **{member}** đã rời khỏi máy chủ.")

@bot.event
async def on_message_delete(message):
    if message.guild and not message.author.bot:
        excerpt = (message.content or "[Không có nội dung văn bản]")[:700]
        await log_event(
            message.guild,
            f"🗑️ Tin nhắn của **{message.author}** bị xóa tại {message.channel.mention}:\n> {excerpt}"
        )

@bot.event
async def on_message_edit(before, after):
    if after.guild and not after.author.bot and before.content != after.content:
        await log_event(
            after.guild,
            f"✏️ **{after.author}** sửa tin nhắn tại {after.channel.mention}:\n"
            f"> Trước: {(before.content or '[trống]')[:500]}\n"
            f"> Sau: {(after.content or '[trống]')[:500]}"
        )

@bot.command(name="help", aliases=["h"])
async def help_command(ctx):
    embed = discord.Embed(
        title="Yami • Trợ giúp",
        description=f"Prefix: `{PREFIX}`",
        color=discord.Color.blurple()
    )
    embed.add_field(name="Cơ bản", value="`.ping` · `.help` · `.rank`", inline=False)
    embed.add_field(
        name="Kiểm duyệt",
        value="`.clear <số>` · `.kick @thành_viên [lý do]` · `.ban @thành_viên [lý do]` · `.timeout @thành_viên <phút> [lý do]` · `.warn @thành_viên [lý do]` · `.warnings @thành_viên`",
        inline=False
    )
    embed.add_field(name="Hỗ trợ", value="`.ticket` · `.close`", inline=False)
    embed.add_field(name="Giveaway", value="`.giveaway <thời_gian> <số_người_trúng> <phần_thưởng>` · `.gwend <message_id>` · `.gwreroll <message_id>`", inline=False)
    embed.set_footer(text="Yami Management")
    await ctx.reply(embed=embed, mention_author=False)

@bot.command()
async def ping(ctx):
    await ctx.reply(f"Pong! `{round(bot.latency * 1000)} ms`")

@bot.command()
@commands.has_permissions(manage_messages=True)
async def clear(ctx, amount: int):
    if not 1 <= amount <= 100:
        return await ctx.reply("Số lượng phải từ 1 đến 100.")
    deleted = await ctx.channel.purge(limit=amount + 1)
    msg = await ctx.send(f"Đã xóa {len(deleted) - 1} tin nhắn.")
    await msg.delete(delay=5)

@bot.command()
@commands.has_permissions(kick_members=True)
async def kick(ctx, member: discord.Member, *, reason="Không nêu lý do"):
    if member == ctx.author or member.top_role >= ctx.author.top_role or member.top_role >= ctx.guild.me.top_role:
        return await ctx.reply("Không thể thực hiện với thành viên này.")
    await member.kick(reason=f"{ctx.author}: {reason}")
    await ctx.reply(f"Đã kick **{member}**. Lý do: {reason}")
    await log_event(ctx.guild, f"👢 {member} bị kick bởi {ctx.author}. Lý do: {reason}")

@bot.command()
@commands.has_permissions(ban_members=True)
async def ban(ctx, member: discord.Member, *, reason="Không nêu lý do"):
    if member == ctx.author or member.top_role >= ctx.author.top_role or member.top_role >= ctx.guild.me.top_role:
        return await ctx.reply("Không thể thực hiện với thành viên này.")
    await member.ban(reason=f"{ctx.author}: {reason}")
    await ctx.reply(f"Đã ban **{member}**. Lý do: {reason}")
    await log_event(ctx.guild, f"🔨 {member} bị ban bởi {ctx.author}. Lý do: {reason}")

@bot.command()
@commands.has_permissions(moderate_members=True)
async def timeout(ctx, member: discord.Member, minutes: int, *, reason="Không nêu lý do"):
    if not 1 <= minutes <= 40320:
        return await ctx.reply("Thời hạn phải từ 1 đến 40320 phút.")
    if member == ctx.author or member.top_role >= ctx.author.top_role or member.top_role >= ctx.guild.me.top_role:
        return await ctx.reply("Không thể thực hiện với thành viên này.")
    await member.timeout(discord.utils.utcnow() + timedelta(minutes=minutes), reason=reason)
    await ctx.reply(f"Đã timeout **{member}** trong {minutes} phút.")
    await log_event(ctx.guild, f"🔇 {member} bị timeout {minutes} phút bởi {ctx.author}. Lý do: {reason}")

@bot.command()
@commands.has_permissions(manage_messages=True)
async def warn(ctx, member: discord.Member, *, reason="Không nêu lý do"):
    if member.bot:
        return await ctx.reply("Không thể cảnh cáo bot.")
    await bot.db.execute(
        "INSERT INTO moderation_warnings(guild_id,user_id,moderator_id,reason) VALUES($1,$2,$3,$4)",
        ctx.guild.id, member.id, ctx.author.id, reason
    )
    await ctx.reply(f"Đã cảnh cáo **{member}**. Lý do: {reason}")
    await log_event(ctx.guild, f"⚠️ {member.mention} bị cảnh cáo bởi {ctx.author}. Lý do: {reason}")

@bot.command()
@commands.has_permissions(manage_messages=True)
async def warnings(ctx, member: discord.Member):
    rows = await bot.db.fetch(
        "SELECT reason, created_at, moderator_id FROM moderation_warnings WHERE guild_id=$1 AND user_id=$2 ORDER BY created_at DESC LIMIT 10",
        ctx.guild.id, member.id
    )
    if not rows:
        return await ctx.reply("Thành viên này chưa có cảnh cáo.")
    lines = [f"• {r['reason']} — <t:{int(r['created_at'].timestamp())}:R>" for r in rows]
    await ctx.reply(f"**Cảnh cáo của {member}:**\n" + "\n".join(lines))

@bot.command()
async def rank(ctx, member: discord.Member = None):
    member = member or ctx.author
    if not bot.db:
        return await ctx.reply("Hệ thống cấp độ chưa kết nối database.")
    row = await bot.db.fetchrow(
        "SELECT xp, level FROM member_xp WHERE guild_id=$1 AND user_id=$2",
        ctx.guild.id, member.id
    )
    if not row:
        return await ctx.reply(f"{member.mention} chưa có XP.")
    await ctx.reply(f"🏅 **{member.display_name}** · Cấp **{row['level']}** · XP **{row['xp']}**")


def parse_giveaway_duration(value):
    match = re.fullmatch(r"([1-9]\d{0,3})(m|h|d)", value.lower())
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2)
    seconds = amount * {"m": 60, "h": 3600, "d": 86400}[unit]
    if seconds < 60 or seconds > 30 * 86400:
        return None
    return seconds


async def giveaway_entries(message):
    try:
        reaction = next((r for r in message.reactions if str(r.emoji) == "🎉"), None)
        if reaction is None:
            return []
        users = [user async for user in reaction.users()]
        return [user for user in users if not user.bot]
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return []


async def finish_giveaway(row, *, reroll=False):
    channel = bot.get_channel(row["channel_id"])
    if channel is None:
        try:
            channel = await bot.fetch_channel(row["channel_id"])
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return None
    try:
        message = await channel.fetch_message(row["message_id"])
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        if not reroll:
            await bot.db.execute(
                "UPDATE giveaways SET status='ended', ended_at=NOW() WHERE message_id=$1",
                row["message_id"]
            )
        return None

    entrants = await giveaway_entries(message)
    previous = set(row.get("winner_ids") or []) if reroll else set()
    eligible = [member for member in entrants if member.id not in previous]
    count = int(row["winner_count"])
    winners = random.sample(eligible, min(count, len(eligible))) if eligible else []

    if reroll:
        if not winners:
            return []
        new_ids = [member.id for member in winners]
        await bot.db.execute(
            "UPDATE giveaways SET winner_ids=array_cat(winner_ids, $1::BIGINT[]) WHERE message_id=$2",
            new_ids, row["message_id"]
        )
        await channel.send(
            f"🔁 **Giveaway được quay lại!** Phần thưởng: **{row['prize']}**\n"
            + "Người trúng mới: " + ", ".join(member.mention for member in winners)
        )
        return winners

    winner_ids = [member.id for member in winners]
    await bot.db.execute(
        "UPDATE giveaways SET status='ended', ended_at=NOW(), winner_ids=$1 WHERE message_id=$2",
        winner_ids, row["message_id"]
    )
    if winners:
        guild = channel.guild
        role = await find_configured_role(guild, "giveaway_winner_role_id", "🎁 — GIVEAWAY WINNER")
        if role:
            for member in winners:
                try: await grant_timed_role(member, role, 3, "giveaway_winner")
                except (discord.Forbidden, discord.HTTPException, ValueError): pass
        await channel.send(
            f"🎉 **Giveaway kết thúc!** Phần thưởng: **{row['prize']}**\n"
            f"Chúc mừng: " + ", ".join(member.mention for member in winners)
        )
    else:
        await channel.send(
            f"🎉 Giveaway **{row['prize']}** đã kết thúc nhưng không có người tham gia hợp lệ."
        )
    return winners


@tasks.loop(seconds=15)
async def giveaway_scheduler():
    if not bot.db:
        return
    rows = await bot.db.fetch(
        "SELECT * FROM giveaways WHERE status='active' AND ends_at <= NOW() ORDER BY ends_at LIMIT 20"
    )
    for row in rows:
        await finish_giveaway(row)


@giveaway_scheduler.before_loop
async def before_giveaway_scheduler():
    await bot.wait_until_ready()


@bot.command(name="giveaway", aliases=["gw"])
@commands.has_permissions(manage_guild=True)
async def giveaway(ctx, duration: str, winner_count: int, *, prize: str):
    if not ctx.guild:
        return
    settings = await settings_for(ctx.guild.id)
    if not settings or not settings["giveaway_enabled"]:
        return await ctx.reply("Giveaway đang tắt. Quản trị viên hãy bật trong Dashboard Yami.")
    seconds = parse_giveaway_duration(duration)
    if seconds is None:
        return await ctx.reply("Thời gian không hợp lệ. Ví dụ: `.giveaway 1h 2 Nitro` (10m, 2h, 1d; tối đa 30 ngày).")
    if not 1 <= winner_count <= 20:
        return await ctx.reply("Số người trúng phải từ 1 đến 20.")
    if not prize.strip() or len(prize) > 200:
        return await ctx.reply("Phần thưởng phải có từ 1 đến 200 ký tự.")

    ends_at = discord.utils.utcnow() + timedelta(seconds=seconds)
    embed = discord.Embed(
        title="🎉 GIVEAWAY",
        description=(
            f"**Phần thưởng:** {prize.strip()}\n"
            f"**Số người trúng:** {winner_count}\n"
            f"**Người tổ chức:** {ctx.author.mention}\n\n"
            "Nhấn reaction 🎉 bên dưới để tham gia!"
        ),
        color=discord.Color.purple()
    )
    embed.add_field(name="Kết thúc", value=f"<t:{int(ends_at.timestamp())}:R>")
    embed.set_footer(text=f"Yami Giveaway • {ctx.guild.id}")
    message = await ctx.send(embed=embed)
    await message.add_reaction("🎉")
    await bot.db.execute(
        """INSERT INTO giveaways
           (guild_id, channel_id, message_id, host_id, prize, winner_count, ends_at)
           VALUES($1,$2,$3,$4,$5,$6,$7)""",
        ctx.guild.id, ctx.channel.id, message.id, ctx.author.id,
        prize.strip(), winner_count, ends_at
    )
    await ctx.reply(f"Đã tạo giveaway **{prize.strip()}**. Mã tin nhắn: `{message.id}`", delete_after=12)


@bot.command(name="gwend")
@commands.has_permissions(manage_guild=True)
async def giveaway_end(ctx, message_id: int):
    row = await bot.db.fetchrow(
        "SELECT * FROM giveaways WHERE guild_id=$1 AND message_id=$2 AND status='active'",
        ctx.guild.id, message_id
    )
    if not row:
        return await ctx.reply("Không tìm thấy giveaway đang diễn ra với mã tin nhắn đó.")
    await finish_giveaway(row)
    await ctx.reply("Đã kết thúc giveaway.")


@bot.command(name="gwreroll")
@commands.has_permissions(manage_guild=True)
async def giveaway_reroll(ctx, message_id: int):
    row = await bot.db.fetchrow(
        "SELECT * FROM giveaways WHERE guild_id=$1 AND message_id=$2 AND status='ended'",
        ctx.guild.id, message_id
    )
    if not row:
        return await ctx.reply("Không tìm thấy giveaway đã kết thúc với mã tin nhắn đó.")
    winners = await finish_giveaway(row, reroll=True)
    if winners is None:
        return await ctx.reply("Không thể truy cập tin nhắn giveaway.")
    if not winners:
        return await ctx.reply("Không còn người tham gia hợp lệ để quay lại.")
    await ctx.reply("Đã quay lại giveaway.")



# ── EVENTS + INDEPENDENT TIMED ROLES ──────────────────────────────────────
async def grant_timed_role(member, role, days, source):
    """Grant/refresh only this role's timer; other role timers are untouched."""
    if not role or role.is_default() or role.managed:
        raise ValueError("Role không hợp lệ hoặc do Discord quản lý.")
    if role >= member.guild.me.top_role:
        raise ValueError("Role Yami phải nằm cao hơn role cần cấp.")
    await member.add_roles(role, reason=f"Yami: {source} ({days} ngày)")
    await bot.db.execute(
        """INSERT INTO timed_role_grants(guild_id,user_id,role_id,expires_at,source)
           VALUES($1,$2,$3,NOW()+($4 * INTERVAL '1 day'),$5)
           ON CONFLICT(guild_id,user_id,role_id) DO UPDATE SET
           expires_at=NOW()+($4 * INTERVAL '1 day'),source=EXCLUDED.source,updated_at=NOW()""",
        member.guild.id, member.id, role.id, days, source
    )

async def find_configured_role(guild, setting_key, default_name):
    settings = await settings_for(guild.id)
    role_id = settings[setting_key] if settings and setting_key in settings else None
    role = guild.get_role(role_id) if role_id else None
    return role or discord.utils.get(guild.roles, name=default_name)

async def close_event(event_id, guild, actor):
    row = await bot.db.fetchrow("SELECT * FROM events WHERE id=$1 AND guild_id=$2", event_id, guild.id)
    if not row or row["status"] != "open":
        return False, "Event không tồn tại hoặc đã đóng."
    host = guild.get_member(row["host_id"])
    if host is None:
        try:
            host = await guild.fetch_member(row["host_id"])
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            host = None
    allowed = actor.id == row["host_id"] or actor.guild_permissions.manage_guild
    if not allowed and host and actor.top_role > host.top_role:
        allowed = True
    if not allowed:
        return False, "Chỉ người tạo Event hoặc người có cấp role cao hơn người tạo mới được đóng đăng ký."
    async with bot.db.acquire() as conn:
        async with conn.transaction():
            locked = await conn.fetchrow("SELECT status FROM events WHERE id=$1 FOR UPDATE", event_id)
            if not locked or locked["status"] != "open":
                return False, "Event đã được đóng trước đó."
            ids = [r["user_id"] for r in await conn.fetch(
                "SELECT user_id FROM event_participants WHERE event_id=$1 ORDER BY joined_at,user_id", event_id
            )]
            updated = await conn.fetchrow(
                "UPDATE events SET status='closed',closed_at=NOW(),participant_ids=$2 WHERE id=$1 RETURNING *",
                event_id, ids
            )
    channel = guild.get_channel(row["channel_id"])
    if channel:
        try:
            msg = await channel.fetch_message(row["message_id"])
            await msg.edit(view=EventView(event_id, closed=True))
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            pass
        ids = list(updated["participant_ids"] or [])
        header = f"📋 **DANH SÁCH THAM GIA CUỐI CÙNG — EVENT #{event_id}**\nTổng người tham gia: **{len(ids)}**\n"
        if not ids:
            await channel.send(header + "Chưa có người tham gia.")
        else:
            # Keep each Discord message below the 2000-character limit.
            chunks, current = [], header
            for index, uid in enumerate(ids, 1):
                line = f"{index}. <@{uid}> (`{uid}`)\n"
                if len(current) + len(line) > 1850:
                    chunks.append(current)
                    current = f"**Danh sách tiếp theo — Event #{event_id}**\n"
                current += line
            chunks.append(current)
            for chunk in chunks:
                await channel.send(chunk, allowed_mentions=discord.AllowedMentions.none())
    return True, f"Đã đóng đăng ký Event #{event_id}; danh sách gồm {len(updated['participant_ids'] or [])} người đã được chốt."

class EventView(discord.ui.View):
    def __init__(self, event_id, closed=False):
        super().__init__(timeout=None)
        self.event_id = int(event_id)
        join = discord.ui.Button(label="THAM GIA", style=discord.ButtonStyle.success,
                                 custom_id=f"yami:event:join:{self.event_id}", disabled=closed)
        close = discord.ui.Button(label="ĐÓNG ĐĂNG KÝ", style=discord.ButtonStyle.danger,
                                  custom_id=f"yami:event:close:{self.event_id}", disabled=closed)
        join.callback = self.join_callback
        close.callback = self.close_callback
        self.add_item(join)
        self.add_item(close)

    async def join_callback(self, interaction):
        async with bot.db.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow("SELECT status FROM events WHERE id=$1 AND guild_id=$2 FOR UPDATE", self.event_id, interaction.guild_id)
                if not row or row["status"] != "open":
                    return await interaction.response.send_message("Event đã đóng đăng ký.", ephemeral=True)
                existing = await conn.fetchrow(
                    "DELETE FROM event_participants WHERE event_id=$1 AND user_id=$2 RETURNING user_id",
                    self.event_id, interaction.user.id
                )
                if existing:
                    count = await conn.fetchval("SELECT COUNT(*) FROM event_participants WHERE event_id=$1", self.event_id)
                    await interaction.response.send_message("Bạn đã rời Event.", ephemeral=True)
                else:
                    await conn.execute("INSERT INTO event_participants(event_id,user_id) VALUES($1,$2)", self.event_id, interaction.user.id)
                    count = await conn.fetchval("SELECT COUNT(*) FROM event_participants WHERE event_id=$1", self.event_id)
                    await interaction.response.send_message(f"Đã ghi nhận tham gia! Hiện có **{count}** người.", ephemeral=True)

    async def close_callback(self, interaction):
        ok, message = await close_event(self.event_id, interaction.guild, interaction.user)
        await interaction.response.send_message(message, ephemeral=True)

@bot.command(name="event")
@commands.guild_only()
async def event_command(ctx, action: str = "help", *, details: str = ""):
    settings = await settings_for(ctx.guild.id)
    if not settings or not settings["events_enabled"]:
        return await ctx.reply("Hệ thống Event đang tắt hoặc chưa được bật trong Dashboard Yami.")
    action = action.lower()
    if action in ("help", "huongdan"):
        return await ctx.reply(
            "**Lệnh Event Yami**\n"
            "`.event create Tên Event | Mô tả` — tạo Event không giới hạn người tham gia.\n"
            "`.event close ID` — đóng đăng ký (người tạo hoặc cấp role cao hơn).\n"
            "`.event winner ID @người_thắng` — chọn một hoặc nhiều người thắng.\n"
            "`.event cancel ID` — hủy Event (Manage Server).\n"
            "`.yamirole event ROLE_ID` / `.yamirole giveaway ROLE_ID` — đặt role thắng.\n"
            "`.rolegrant @thành_viên @role SỐ_NGÀY` — cấp role có hạn riêng."
        )
    if action == "create":
        if not ctx.author.guild_permissions.manage_guild:
            return await ctx.reply("Bạn cần quyền Manage Server để tạo Event.")
        parts = details.split("|", 1)
        title = parts[0].strip()
        description = parts[1].strip() if len(parts) > 1 else ""
        if not title or len(title) > 180 or len(description) > 1200:
            return await ctx.reply("Tên Event tối đa 180 ký tự; mô tả tối đa 1.200 ký tự. Dùng `.event create Tên | Mô tả`.")
        embed = discord.Embed(title=f"🎉 {title}", description=(description or "Hãy nhấn nút bên dưới để tham gia!") +
                              "\n\n**Không giới hạn số lượng người tham gia.**", color=discord.Color.blurple())
        embed.add_field(name="Người tổ chức", value=ctx.author.mention)
        embed.add_field(name="Trạng thái", value="🟢 Đang mở đăng ký")
        embed.set_footer(text="Yami Events • Nhấn THAM GIA để đăng ký hoặc nhấn lại để rời Event")
        msg = await ctx.send(embed=embed)
        row = await bot.db.fetchrow(
            "INSERT INTO events(guild_id,channel_id,message_id,host_id,title,description) VALUES($1,$2,$3,$4,$5,$6) RETURNING id",
            ctx.guild.id, ctx.channel.id, msg.id, ctx.author.id, title, description
        )
        await msg.edit(view=EventView(row["id"]))
        return await ctx.reply(f"Đã tạo Event **#{row['id']}**. Không giới hạn người tham gia.", delete_after=12)
    if action == "close":
        try: event_id = int(details.strip())
        except ValueError: return await ctx.reply("Dùng `.event close ID`.")
        ok, message = await close_event(event_id, ctx.guild, ctx.author)
        return await ctx.reply(message)
    if action == "winner":
        bits = details.split(maxsplit=1)
        if len(bits) < 2 or not bits[0].isdigit():
            return await ctx.reply("Dùng `.event winner ID @người_thắng`.")
        event_id = int(bits[0])
        row = await bot.db.fetchrow("SELECT * FROM events WHERE id=$1 AND guild_id=$2 AND status='closed'", event_id, ctx.guild.id)
        if not row:
            return await ctx.reply("Không tìm thấy Event đã chốt danh sách.")
        if ctx.author.id != row["host_id"] and not ctx.author.guild_permissions.manage_guild:
            host = ctx.guild.get_member(row["host_id"])
            if not host or ctx.author.top_role <= host.top_role:
                return await ctx.reply("Bạn không có quyền chọn người thắng Event này.")
        members = list(dict.fromkeys(ctx.message.mentions))
        ids = {r["user_id"] for r in await bot.db.fetch("SELECT user_id FROM event_participants WHERE event_id=$1", event_id)}
        winners = [m for m in members if m.id in ids and not m.bot]
        if not winners:
            return await ctx.reply("Hãy tag ít nhất một người có trong danh sách tham gia đã chốt.")
        role = await find_configured_role(ctx.guild, "event_winner_role_id", "🏆 — EVENT WINNER")
        if not role:
            return await ctx.reply("Chưa tìm thấy role `🏆 — EVENT WINNER`. Hãy tạo role này và đặt role Yami cao hơn nó.")
        granted, failed = [], []
        for member in winners:
            try:
                await grant_timed_role(member, role, 7, "event_winner")
                granted.append(member.mention)
            except (discord.Forbidden, discord.HTTPException, ValueError):
                failed.append(member.mention)
        await bot.db.execute("UPDATE events SET winner_ids=$1 WHERE id=$2", [m.id for m in winners], event_id)
        result = f"🏆 **Event #{event_id} — Người thắng:** {', '.join(granted) if granted else 'Không cấp được role.'}\nRole `{role.name}` có hạn **7 ngày**."
        if failed: result += "\nKhông cấp được role cho: " + ", ".join(failed)
        return await ctx.send(result)
    if action == "cancel":
        if not ctx.author.guild_permissions.manage_guild:
            return await ctx.reply("Bạn cần quyền Manage Server để hủy Event.")
        try: event_id = int(details.strip())
        except ValueError: return await ctx.reply("Dùng `.event cancel ID`.")
        row = await bot.db.fetchrow("UPDATE events SET status='cancelled' WHERE id=$1 AND guild_id=$2 AND status='open' RETURNING *", event_id, ctx.guild.id)
        if not row: return await ctx.reply("Không tìm thấy Event đang mở.")
        channel = ctx.guild.get_channel(row["channel_id"])
        if channel:
            try:
                msg = await channel.fetch_message(row["message_id"])
                await msg.edit(view=EventView(event_id, closed=True))
            except discord.HTTPException: pass
        return await ctx.reply(f"Đã hủy Event #{event_id}.")
    await ctx.reply("Không nhận diện được thao tác. Dùng `.event help`.")

@bot.command(name="yamirole")
@commands.has_permissions(manage_guild=True)
async def yami_role_config(ctx, role_type: str, role_id: int):
    role = ctx.guild.get_role(role_id)
    if not role:
        return await ctx.reply("Không tìm thấy role trong server.")
    if role >= ctx.guild.me.top_role or role.managed or role.is_default():
        return await ctx.reply("Role Yami phải cao hơn role cần cấp; không dùng @everyone hoặc role do tích hợp quản lý.")
    key = {"event": "event_winner_role_id", "giveaway": "giveaway_winner_role_id"}.get(role_type.lower())
    if not key:
        return await ctx.reply("Dùng `.yamirole event ROLE_ID` hoặc `.yamirole giveaway ROLE_ID`.")
    await bot.db.execute(
        f"INSERT INTO guild_settings(guild_id,guild_name,{key}) VALUES($1,$2,$3) "
        f"ON CONFLICT(guild_id) DO UPDATE SET {key}=EXCLUDED.{key},updated_at=NOW()",
        ctx.guild.id, ctx.guild.name, role.id
    )
    await ctx.reply(f"Đã đặt role {role.mention} cho {role_type.lower()}.")

@bot.command(name="rolegrant")
@commands.has_permissions(manage_guild=True)
async def role_grant_command(ctx, member: discord.Member, role: discord.Role, days: int):
    if not 1 <= days <= 3650:
        return await ctx.reply("Thời hạn role phải từ 1 đến 3.650 ngày.")
    try:
        await grant_timed_role(member, role, days, "manual")
    except (discord.Forbidden, discord.HTTPException, ValueError) as exc:
        return await ctx.reply(f"Không thể cấp role: {exc}")
    await ctx.reply(f"Đã cấp {role.mention} cho {member.mention} trong **{days} ngày**. Timer của role khác không bị ảnh hưởng.")

@tasks.loop(seconds=30)
async def role_expiry_scheduler():
    if not bot.db: return
    rows = await bot.db.fetch("SELECT * FROM timed_role_grants WHERE expires_at <= NOW() ORDER BY expires_at LIMIT 100")
    for row in rows:
        guild = bot.get_guild(row["guild_id"])
        if guild is None:
            continue
        if guild:
            member = guild.get_member(row["user_id"])
            if member is None:
                try: member = await guild.fetch_member(row["user_id"])
                except (discord.NotFound, discord.Forbidden, discord.HTTPException): member = None
            role = guild.get_role(row["role_id"])
            if member and role:
                try: await member.remove_roles(role, reason="Yami: role hết hạn")
                except (discord.Forbidden, discord.HTTPException): continue
        await bot.db.execute(
            "DELETE FROM timed_role_grants WHERE guild_id=$1 AND user_id=$2 AND role_id=$3 AND expires_at=$4",
            row["guild_id"], row["user_id"], row["role_id"], row["expires_at"]
        )

@role_expiry_scheduler.before_loop
async def before_role_expiry_scheduler():
    await bot.wait_until_ready()

@bot.event
async def on_member_update(before, after):
    # Booster is permanent while boosting; it is never placed in the timed-role table.
    if before.premium_since == after.premium_since:
        return
    role = discord.utils.get(after.guild.roles, name="💎 — BOOSTER") or discord.utils.get(after.guild.roles, name="BOOSTER")
    if not role or role >= after.guild.me.top_role:
        return
    if after.premium_since is not None:
        try: await after.add_roles(role, reason="Yami: thành viên bắt đầu boost server")
        except (discord.Forbidden, discord.HTTPException): pass
    else:
        try: await after.remove_roles(role, reason="Yami: thành viên kết thúc boost server")
        except (discord.Forbidden, discord.HTTPException): pass


async def create_ticket_channel(guild, member):
    settings = await settings_for(guild.id)
    if not settings or not settings["ticket_enabled"]:
        raise RuntimeError("Hệ thống ticket hiện đang tắt.")
    prefix = (settings.get("ticket_name_prefix") or "ticket").strip().lower()
    prefix = re.sub(r"[^a-z0-9-]", "-", prefix)[:20] or "ticket"
    existing = [ch for ch in guild.text_channels if ch.topic and f"yami-ticket-owner:{member.id}" in ch.topic]
    max_open = max(1, min(10, int(settings.get("ticket_max_open") or 1)))
    if len(existing) >= max_open:
        raise RuntimeError(f"Bạn đã đạt giới hạn {max_open} ticket đang mở: " + ", ".join(ch.mention for ch in existing))
    category = guild.get_channel(settings.get("ticket_category_id")) if settings.get("ticket_category_id") else None
    if category and not isinstance(category, discord.CategoryChannel):
        category = None
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        member: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
        guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True, read_message_history=True),
    }
    support_role = guild.get_role(settings.get("ticket_support_role_id")) if settings.get("ticket_support_role_id") else None
    if support_role:
        overwrites[support_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_messages=True)
    channel = await guild.create_text_channel(
        name=f"{prefix}-{member.name.lower().replace(' ', '-')[:35]}", category=category,
        overwrites=overwrites, topic=f"yami-ticket-owner:{member.id}", reason=f"Ticket được tạo bởi {member}"
    )
    greeting = settings.get("ticket_greeting") or "Xin chào! Hãy mô tả vấn đề của bạn."
    mentions = member.mention + (f" {support_role.mention}" if support_role else "")
    await channel.send(f"{mentions}\n{greeting}\nDùng `.close` để đóng ticket.")
    log_channel = guild.get_channel(settings.get("ticket_log_channel_id")) if settings.get("ticket_log_channel_id") else None
    if log_channel:
        await log_channel.send(f"🎫 Ticket mới: {channel.mention} • Người tạo: {member.mention}")
    return channel


class TicketPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Ticket", emoji="📩", style=discord.ButtonStyle.primary, custom_id="yami:ticket:create")
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Acknowledge the Discord interaction immediately. Creating a channel,
        # applying permission overwrites and sending log messages can exceed 3s.
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            if interaction.guild is None:
                return await interaction.followup.send(
                    "Ticket chỉ có thể được mở trong máy chủ Discord.", ephemeral=True
                )
            channel = await create_ticket_channel(interaction.guild, interaction.user)
            await interaction.followup.send(
                f"Đã tạo ticket của bạn: {channel.mention}", ephemeral=True
            )
        except RuntimeError as exc:
            await interaction.followup.send(str(exc), ephemeral=True)
        except discord.Forbidden:
            await interaction.followup.send(
                "Yami thiếu quyền tạo kênh hoặc phân quyền ticket. Hãy cấp quyền Manage Channels và View Channels.",
                ephemeral=True,
            )
        except discord.HTTPException as exc:
            print(f"[TICKET] Discord API error while creating ticket: {type(exc).__name__}: {exc}")
            await interaction.followup.send(
                "Discord không thể tạo kênh ticket lúc này. Hãy kiểm tra quyền của bot và thử lại.",
                ephemeral=True,
            )
        except Exception as exc:
            print(f"[TICKET] Unexpected error: {type(exc).__name__}: {exc}")
            await interaction.followup.send(
                "Đã xảy ra lỗi khi tạo ticket. Lỗi đã được ghi vào log bot.", ephemeral=True
            )


@bot.command(name="ticketpanel")
@commands.has_permissions(manage_guild=True)
async def ticketpanel(ctx):
    settings = await settings_for(ctx.guild.id)
    if not settings or not settings["ticket_enabled"]:
        return await ctx.reply("Hãy bật Hệ thống Ticket trong Dashboard trước.")
    panel_channel_id = settings.get("ticket_panel_channel_id")
    channel = ctx.guild.get_channel(panel_channel_id) if panel_channel_id else None
    if not isinstance(channel, discord.TextChannel):
        return await ctx.reply("Chưa chọn Kênh đăng bảng Ticket hợp lệ trong Dashboard.")
    title = settings.get("ticket_panel_title") or "Support"
    description = settings.get("ticket_panel_description") or "Mở ticket để liên hệ đội ngũ hỗ trợ."
    color_text = settings.get("ticket_panel_color") or "#B026FF"
    try:
        color = discord.Color(int(color_text.lstrip("#"), 16))
    except ValueError:
        color = discord.Color.purple()
    embed = discord.Embed(title=title, description=description, color=color)
    label = settings.get("ticket_button_label") or "Ticket"
    emoji = settings.get("ticket_button_emoji") or "📩"
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label=label[:80], emoji=emoji[:32], style=discord.ButtonStyle.primary, custom_id="yami:ticket:create"))
    await channel.send(embed=embed, view=view)
    await ctx.reply(f"Đã đăng bảng Ticket tại {channel.mention}.")


@bot.command()
async def ticket(ctx):
    settings = await settings_for(ctx.guild.id)
    panel_channel_id = settings.get("ticket_panel_channel_id") if settings else None
    if panel_channel_id and ctx.channel.id != panel_channel_id:
        return await ctx.reply(f"Vui lòng tạo ticket tại <#{panel_channel_id}>.")
    try:
        channel = await create_ticket_channel(ctx.guild, ctx.author)
        await ctx.reply(f"Đã tạo ticket: {channel.mention}")
    except RuntimeError as exc:
        await ctx.reply(str(exc))
    except discord.Forbidden:
        await ctx.reply("Yami thiếu quyền tạo kênh hoặc phân quyền ticket.")

@bot.command()
async def close(ctx):
    if not ctx.channel.topic or "yami-ticket-owner:" not in ctx.channel.topic:
        return await ctx.reply("Lệnh này chỉ dùng trong kênh ticket Yami.")
    settings = await settings_for(ctx.guild.id)
    owner_id = int(ctx.channel.topic.split("yami-ticket-owner:", 1)[1].split()[0])
    support_role_id = settings.get("ticket_support_role_id") if settings else None
    support_role = ctx.guild.get_role(support_role_id) if support_role_id else None
    is_support = bool(support_role and support_role in ctx.author.roles)
    if ctx.author.id != owner_id and not (ctx.author.guild_permissions.manage_channels or is_support):
        return await ctx.reply("Chỉ người tạo ticket hoặc đội ngũ hỗ trợ mới có thể đóng ticket.")
    log_channel_id = settings.get("ticket_log_channel_id") if settings else None
    log_channel = ctx.guild.get_channel(log_channel_id) if log_channel_id else None
    if log_channel: await log_channel.send(f"🔒 Ticket `{ctx.channel.name}` đã đóng bởi {ctx.author.mention}.")
    await ctx.reply("Ticket sẽ được đóng sau 3 giây.")
    await asyncio.sleep(3)
    await ctx.channel.delete(reason=f"Ticket đóng bởi {ctx.author}")

@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.reply("Bạn không có quyền dùng lệnh này.")
    elif isinstance(error, commands.BotMissingPermissions):
        await ctx.reply("Yami thiếu quyền cần thiết.")
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.reply(f"Thiếu tham số. Dùng `{PREFIX}help` để xem hướng dẫn.")
    elif isinstance(error, commands.BadArgument):
        await ctx.reply("Tham số không hợp lệ.")
    elif isinstance(error, commands.CommandNotFound):
        return
    else:
        print(f"Command error: {error}")
        await ctx.reply("Đã xảy ra lỗi khi thực hiện lệnh.")

def prepare_database_url(raw_url: str) -> tuple[str, str]:
    """Chuẩn hóa URL PostgreSQL và lấy hostname để báo lỗi an toàn."""
    parsed = urlsplit(raw_url)
    if parsed.scheme not in ("postgres", "postgresql"):
        raise RuntimeError("DATABASE_URL không hợp lệ: cần URL postgres:// hoặc postgresql://.")
    if not parsed.hostname:
        raise RuntimeError("DATABASE_URL không có hostname PostgreSQL.")
    # asyncpg/Render: dùng SSL cho kết nối database từ máy chủ bên ngoài.
    normalized = raw_url
    if parsed.scheme == "postgres":
        normalized = urlunsplit(("postgresql", parsed.netloc, parsed.path, parsed.query, parsed.fragment))
    return normalized, parsed.hostname


async def connect_database():
    if not DATABASE_URL:
        raise RuntimeError("Thiếu DATABASE_URL trong Variables của SillyDev.")
    db_url, db_host = prepare_database_url(DATABASE_URL)
    print(f"[DATABASE] Đang kết nối PostgreSQL host={db_host}")
    last_error = None
    for attempt in range(1, 6):
        try:
            pool = await asyncpg.create_pool(
                dsn=db_url,
                min_size=1,
                max_size=5,
                ssl="require",
                timeout=20,
                command_timeout=60,
            )
            print("[DATABASE] Kết nối PostgreSQL thành công.")
            return pool
        except (OSError, asyncpg.PostgresError, asyncio.TimeoutError) as exc:
            last_error = exc
            print(f"[DATABASE] Kết nối lần {attempt}/5 thất bại: {type(exc).__name__}: {exc}")
            if attempt < 5:
                await asyncio.sleep(min(attempt * 3, 12))

    if isinstance(last_error, socket.gaierror):
        raise RuntimeError(
            f"Không phân giải được hostname PostgreSQL '{db_host}'. "
            "SillyDev không truy cập được Internal Database URL của Render. "
            "Hãy đặt DATABASE_URL bằng External Database URL trong Render > PostgreSQL > Connect."
        ) from last_error
    raise RuntimeError(
        f"Không kết nối được PostgreSQL tại host '{db_host}'. "
        "Kiểm tra External Database URL, mật khẩu và trạng thái database trên Render."
    ) from last_error


async def main():
    if not TOKEN:
        raise RuntimeError("Thiếu DISCORD_TOKEN trong biến môi trường của SillyDev.")
    bot.db = await connect_database()
    await ensure_schema()
    bot.add_view(TicketPanelView())
    try:
        await bot.start(TOKEN)
    finally:
        await bot.db.close()

if __name__ == "__main__":
    asyncio.run(main())
