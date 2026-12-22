import os\nfrom datetime import timedelta
import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
PREFIX = os.getenv("BOT_PREFIX", ",")

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix=commands.when_mentioned_or(PREFIX),
                   intents=intents, help_command=None)

@bot.event
async def on_ready():
    print(f"Yami is online as {bot.user} (ID: {bot.user.id})")

@bot.command(name="help", aliases=["h"])
async def help_command(ctx):
    embed = discord.Embed(
        title="Yami • Trợ giúp",
        description="Bot quản lý máy chủ Discord",
        color=discord.Color.blurple()
    )
    embed.add_field(name="Quản lý", value="`,ping` · `,clear <số>` · `,kick @thành_viên [lý do]` · `,ban @thành_viên [lý do]`", inline=False)
    embed.add_field(name="Kiểm duyệt", value="`,timeout @thành_viên <phút> [lý do]`", inline=False)
    embed.set_footer(text="Yami Management")
    await ctx.reply(embed=embed, mention_author=False)

@bot.command()
async def ping(ctx):
    await ctx.reply(f"Pong! `{round(bot.latency * 1000)} ms`")

@bot.command()
@commands.has_permissions(manage_messages=True)
async def clear(ctx, amount: int):
    if amount < 1 or amount > 100:
        return await ctx.reply("Số lượng phải từ 1 đến 100.")
    deleted = await ctx.channel.purge(limit=amount + 1)
    msg = await ctx.send(f"Đã xóa {len(deleted)-1} tin nhắn.")
    await msg.delete(delay=5)

@bot.command()
@commands.has_permissions(kick_members=True)
async def kick(ctx, member: discord.Member, *, reason="Không nêu lý do"):
    if member == ctx.author or member.top_role >= ctx.author.top_role:
        return await ctx.reply("Không thể thực hiện với thành viên này.")
    await member.kick(reason=f"{ctx.author}: {reason}")
    await ctx.reply(f"Đã kick **{member}**. Lý do: {reason}")

@bot.command()
@commands.has_permissions(ban_members=True)
async def ban(ctx, member: discord.Member, *, reason="Không nêu lý do"):
    if member == ctx.author or member.top_role >= ctx.author.top_role:
        return await ctx.reply("Không thể thực hiện với thành viên này.")
    await member.ban(reason=f"{ctx.author}: {reason}")
    await ctx.reply(f"Đã ban **{member}**. Lý do: {reason}")

@bot.command()
@commands.has_permissions moderate_members=True
async def timeout(ctx, member: discord.Member, minutes: int, *, reason="Không nêu lý do"):
    if minutes < 1 or minutes > 40320:
        return await ctx.reply("Thời hạn phải từ 1 đến 40320 phút.")
    if member == ctx.author or member.top_role >= ctx.author.top_role:
        return await ctx.reply("Không thể thực hiện với thành viên này.")
    await member.timeout(discord.utils.utcnow() + timedelta(minutes=minutes), reason=reason)
    await ctx.reply(f"Đã timeout **{member}** trong {minutes} phút.")

@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.reply("M không có quyền dùng lệnh này.")
    elif isinstance(error, commands.BotMissingPermissions):
        await ctx.reply("Yami thiếu quyền cần thiết.")
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.reply("Thiếu tham số. Dùng `,help` để xem hướng dẫn.")
    elif isinstance(error, commands.BadArgument):
        await ctx.reply("Tham số không hợp lệ.")
    elif isinstance(error, commands.CommandNotFound):
        return
    else:
        print(f"Command error: {error}")
        await ctx.reply("Đã xảy ra lỗi khi thực hiện lệnh.")

if not TOKEN:
    raise RuntimeError("Thiếu DISCORD_TOKEN trong biến môi trường.")
bot.run(TOKEN)
