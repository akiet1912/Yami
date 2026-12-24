import asyncio
import os
from collections import defaultdict, deque
from datetime import timedelta

import asyncpg
import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL", "")
PREFIX = os.getenv("BOT_PREFIX", ".")

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix=commands.when_mentioned_or(PREFIX), intents=intents, help_command=None)
bot.db = None
spam_cache = defaultdict(lambda: deque(maxlen=6))

SCHEMA = """
CREATE TABLE IF NOT EXISTS guild_settings (
 guild_id BIGINT PRIMARY KEY, guild_name TEXT NOT NULL DEFAULT '',
 welcome_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 logging_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 anti_spam_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 leveling_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 ticket_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 giveaway_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 welcome_channel_id BIGINT, log_channel_id BIGINT,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

async def get_settings(guild_id):
    if not bot.db:
        return None
    return await bot.db.fetchrow("SELECT * FROM guild_settings WHERE guild_id=$1", guild_id)

@bot.event
async def on_ready():
    print(f"Yami online: {bot.user} ({bot.user.id})")
    print(f"Prefix: {PREFIX}")

@bot.event
async def on_message(message):
    if message.author.bot or not message.guild:
        return
    settings = await get_settings(message.guild.id)
    if settings and settings["anti_spam_enabled"]:
        now = message.created_at.timestamp()
        key = (message.guild.id, message.author.id)
        cache = spam_cache[key]
        cache.append(now)
        if len(cache) >= 5 and now - cache[0] <= 5:
            try:
                await message.delete()
                await message.author.timeout(timedelta(seconds=30), reason="Yami Anti-Spam")
                await message.channel.send(f"{message.author.mention} đã bị timeout 30 giây do gửi tin nhắn quá nhanh.", delete_after=6)
            except discord.Forbidden:
                pass
            cache.clear()
            return
    await bot.process_commands(message)

@bot.event
async def on_member_join(member):
    settings = await get_settings(member.guild.id)
    if not settings:
        return
    if settings["welcome_enabled"]:
        channel_id = settings["welcome_channel_id"]
        channel = member.guild.get_channel(channel_id) if channel_id else member.guild.system_channel
        if channel:
            embed = discord.Embed(title="Chào mừng đến với máy chủ!", description=f"Xin chào {member.mention}, chúc bạn có khoảng thời gian vui vẻ tại **{member.guild.name}**!", color=discord.Color.blurple())
            embed.set_thumbnail(url=member.display_avatar.url)
            await channel.send(embed=embed)
    if settings["logging_enabled"] and settings["log_channel_id"]:
        channel = member.guild.get_channel(settings["log_channel_id"])
        if channel:
            await channel.send(f"📥 {member.mention} đã tham gia máy chủ.")

@bot.command(name="help", aliases=["h"])
async def help_command(ctx):
    embed = discord.Embed(title="Yami • Trợ giúp", description=f"Prefix: `{PREFIX}`", color=discord.Color.blurple())
    embed.add_field(name="Cơ bản", value=f"`{PREFIX}ping` · `{PREFIX}help`", inline=False)
    embed.add_field(name="Kiểm duyệt", value=f"`{PREFIX}clear <số>` · `{PREFIX}kick @thành_viên [lý do]` · `{PREFIX}ban @thành_viên [lý do]` · `{PREFIX}timeout @thành_viên <phút> [lý do]`", inline=False)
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

@bot.command()
@commands.has_permissions(ban_members=True)
async def ban(ctx, member: discord.Member, *, reason="Không nêu lý do"):
    if member == ctx.author or member.top_role >= ctx.author.top_role or member.top_role >= ctx.guild.me.top_role:
        return await ctx.reply("Không thể thực hiện với thành viên này.")
    await member.ban(reason=f"{ctx.author}: {reason}")
    await ctx.reply(f"Đã ban **{member}**. Lý do: {reason}")

@bot.command()
@commands.has_permissions(moderate_members=True)
async def timeout(ctx, member: discord.Member, minutes: int, *, reason="Không nêu lý do"):
    if not 1 <= minutes <= 40320:
        return await ctx.reply("Thời hạn phải từ 1 đến 40320 phút.")
    if member == ctx.author or member.top_role >= ctx.author.top_role or member.top_role >= ctx.guild.me.top_role:
        return await ctx.reply("Không thể thực hiện với thành viên này.")
    await member.timeout(discord.utils.utcnow() + timedelta(minutes=minutes), reason=reason)
    await ctx.reply(f"Đã timeout **{member}** trong {minutes} phút.")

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
    if DATABASE_URL:
        bot.db = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=5)
        async with bot.db.acquire() as conn:
            await conn.execute(SCHEMA)
    else:
        print("WARNING: DATABASE_URL chưa có; dashboard settings chưa đồng bộ với bot.")
    try:
        await bot.start(TOKEN)
    finally:
        if bot.db:
            await bot.db.close()

if __name__ == "__main__":
    asyncio.run(main())
