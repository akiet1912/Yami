import asyncio
import os
import re
import time
from collections import defaultdict, deque
from datetime import timedelta

import asyncpg
import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL", "")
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

@bot.command()
async def ticket(ctx):
    settings = await settings_for(ctx.guild.id)
    if not settings or not settings["ticket_enabled"]:
        return await ctx.reply("Hệ thống ticket hiện đang tắt.")
    existing = discord.utils.get(ctx.guild.text_channels, name=f"ticket-{ctx.author.id}")
    if existing:
        return await ctx.reply(f"Bạn đã có ticket: {existing.mention}")
    overwrites = {
        ctx.guild.default_role: discord.PermissionOverwrite(view_channel=False),
        ctx.author: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
        ctx.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)
    }
    channel = await ctx.guild.create_text_channel(
        name=f"ticket-{ctx.author.id}", overwrites=overwrites,
        reason=f"Ticket được tạo bởi {ctx.author}"
    )
    await channel.send(f"{ctx.author.mention} hãy mô tả vấn đề của bạn. Nhân viên hỗ trợ có thể dùng `.close` để đóng ticket.")
    await ctx.reply(f"Đã tạo ticket: {channel.mention}")

@bot.command()
@commands.has_permissions(manage_channels=True)
async def close(ctx):
    if not ctx.channel.name.startswith("ticket-"):
        return await ctx.reply("Lệnh này chỉ dùng trong kênh ticket.")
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

async def main():
    if not TOKEN:
        raise RuntimeError("Thiếu DISCORD_TOKEN trong biến môi trường.")
    if not DATABASE_URL:
        raise RuntimeError("Thiếu DATABASE_URL. Bot và dashboard cần dùng chung PostgreSQL.")
    bot.db = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=5)
    await ensure_schema()
    try:
        await bot.start(TOKEN)
    finally:
        await bot.db.close()

if __name__ == "__main__":
    asyncio.run(main())
