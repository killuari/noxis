import discord, os
from discord.ext import commands
from dotenv import load_dotenv
from managers.items import ItemManager
from managers.database import DatabaseManager
from cogs import add_core_cogs
from managers.inventory import InventoryManager
from managers.expedition import ExpeditionManager
from managers.economy import EconomyManager
from managers.jobs import JobManager
from bets import BetCommands, BetManager
from views import GetStarted
 
intents = discord.Intents.all()
client = commands.Bot(command_prefix="=", intents=intents)

load_dotenv() 
TOKEN = os.getenv("BOT_TOKEN")

@client.event
async def on_ready():
    await DatabaseManager.init_database()
    await ExpeditionManager.load_all()
    await ItemManager.load_all()
    await JobManager.load_all()
    await DatabaseManager.add_column_to_table("database.db","users", "job", "TIMESTAMP")
    await DatabaseManager.add_column_to_table("database.db","last_used", "job", "TIMESTAMP")
    await DatabaseManager.add_column_to_table("database.db","last_used", "resign_cooldown", "TIMESTAMP")

    await add_core_cogs(client)  
    await client.add_cog(BetCommands(client))  
    await client.tree.sync()

@client.event
async def on_guild_join(guild: discord.Guild):
    all_channels = await guild.fetch_channels() 
    
    for channel in all_channels:
        if channel.name.lower() in ["general", "chat", "allgemein"]:
            await channel.send(embed=discord.Embed(title="Hi I'm **Noxis**!", description="Click on **Get Started** to create an account in order to be able to start playing!", color=discord.Color.from_str("#607bff")), view=GetStarted())
            return
            
@client.event
async def on_member_join(member):
    await member.send(embed=discord.Embed(title="Welcome on this Server!", description="Click on **Get Started** to create an account in order to be able to start playing!", color=discord.Color.from_str("#607bff")), view=GetStarted())


client.run(TOKEN)
