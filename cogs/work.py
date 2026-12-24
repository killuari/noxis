import aiofiles
import aiosqlite
import datetime
import json
import random

import discord
from discord import app_commands
from discord.ext import commands

from cogs.shared import get_started
from managers.database import DatabaseManager
from managers.economy import EconomyManager
from managers.jobs import JobManager
from managers.knowledge import KnowledgeManager
from managers.level import LevelManager
from managers.user import UserManager
from views import JobList, JobResign, WorkQuiz


class WorkCommands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.work_group = app_commands.Group(name="work", description="Job related commands")
        self.work_group.command(name="list", description="Shows all available jobs")(self.work_list)
        self.work_group.command(name="resign", description="Resign from your current job")(self.work_resign)
        self.work_group.command(name="start", description="Start a work shift at your job")(self.work_start)
        self.work_group.command(name="apply", description="Apply for a new job")(self.work_apply)
        self.bot.tree.add_command(self.work_group)

    async def job_autocomplete(self, interaction: discord.Interaction, current: str):
        return [
            app_commands.Choice(name=job["name"], value=job["job_id"])
            for job in JobManager.jobs.values()
            if current.lower() in job["name"].lower()
        ][:25]  # Discord allows max. 25 choices

    @app_commands.autocomplete(job=job_autocomplete)
    async def work_apply(self, interaction: discord.Interaction, job: str):
        if not await UserManager.user_exists(interaction.user.id):
            await get_started(interaction, interaction.user.id)
            return

        current_time = datetime.datetime.now()
        async with aiosqlite.connect("database.db") as db:
            cursor = await db.cursor()
            await cursor.execute("SELECT resign_cooldown FROM last_used WHERE user_id=?", (interaction.user.id,))
            row = await cursor.fetchone()
            if row and row[0]:
                try:
                    cooldown_until = datetime.datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S.%f")
                    if current_time < cooldown_until:
                        timestamp = int(cooldown_until.timestamp())
                        embed = discord.Embed(
                            title="Resignation Cooldown",
                            description=f"You can only apply for a new job after your resignation cooldown! Try again: <t:{timestamp}:R>",
                            color=discord.Color.red()
                        )
                        await interaction.response.send_message(embed=embed, ephemeral=True)
                        return
                except Exception:
                    pass

            await cursor.execute("SELECT job FROM users WHERE user_id=?", (interaction.user.id,))
            user_job_row = await cursor.fetchone()
            
            if user_job_row and user_job_row[0]:
                if user_job_row[0] == job:
                    embed = discord.Embed(
                        title="Already Employed",
                        description="You already have this job.",
                        color=discord.Color.red()
                    )
                    await interaction.response.send_message(embed=embed, ephemeral=True)
                    return
                
                else:
                    embed = discord.Embed(
                        title="Already Employed",
                        description="You already have a job. Please resign first before applying for a new one.",
                        color=discord.Color.red()
                    )
                    await interaction.response.send_message(embed=embed, ephemeral=True)
                    return

        user_knowledge = await KnowledgeManager.get_knowledge(interaction.user.id)
        user_level = (await LevelManager.get_lvl_exp(interaction.user.id))[0]
        job = await JobManager.get_job(job)
        
        if not job:
            embed = discord.Embed(
                title="Job not found",
                description="Job does not exist.",
                color=discord.Color.red()
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        if user_level < job.required_level:
            embed = discord.Embed(
                title="Requirements not met",
                description=f"You need at least level {job.required_level} for this job.",
                color=discord.Color.red()
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        missing = []

        for category, rank in job.required_knowledge.items():
            req_lower = rank.lower()
            numeric_req = KnowledgeManager.KNOWLEDGE_THRESHOLDS.get(req_lower, 0)
            display_rank = req_lower.capitalize()

            if numeric_req and user_knowledge.get(category, 0) < numeric_req:
                missing.append(f"{category.capitalize()}: {display_rank}")

        if missing:
            embed = discord.Embed(
                title="Requirements not met",
                description=f"You need these ranks in the following categories: {', '.join(missing)}",
                color=discord.Color.red()
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        async with aiosqlite.connect("database.db") as db:
            cursor = await db.cursor()
            await cursor.execute("UPDATE users SET job=? WHERE user_id=?", (job.job_id, interaction.user.id))
            await db.commit()

        embed = discord.Embed(title="Job application successful",
                              description=f"You have successfully applied for **{job.name}**!",
                              color=discord.Color.green())
        
        embed.add_field(name="Salary",
                        value=f"`{job.salary:,}$` per shift",
                        inline=True)
        
        embed.add_field(name="Cooldown",
                        value=f"`{job.cooldown} min` between shifts",
                        inline=True)

        embed.set_footer(text="💡The more knowledge you obtain, the more jobs you can apply for!")
        await interaction.response.send_message(embed=embed)

    async def work_resign(self, interaction: discord.Interaction):
        if not await UserManager.user_exists(interaction.user.id):
            await get_started(interaction, interaction.user.id)
            return

        async with aiosqlite.connect("database.db") as db:
            cursor = await db.cursor()
            await cursor.execute("SELECT job FROM users WHERE user_id=?", (interaction.user.id,))
            job_row = await cursor.fetchone()
            if not job_row or not job_row[0]:
                embed = discord.Embed(
                    title="No job found",
                    description="You don't have a job to resign from.",
                    color=discord.Color.red()
                )
                await interaction.response.send_message(embed=embed, ephemeral=True)
                return

        embed = discord.Embed(title="Job resignation",
                              description="Are you sure you want to resign from your job? There is a `1 day` cooldown to apply for a new one.\nSign below to confirm:",
                              color=discord.Color.orange())
        await interaction.response.send_message(embed=embed, view=JobResign(interaction))

    async def work_list(self, interaction: discord.Interaction):
        if not await UserManager.user_exists(interaction.user.id):
            await get_started(interaction, interaction.user.id)
            return

        async with aiosqlite.connect("database.db") as db:
            cursor = await db.cursor()
            await cursor.execute("SELECT job FROM users WHERE user_id=?", (interaction.user.id,))
            job_row = await cursor.fetchone()
            current_job_id = job_row[0] if job_row and job_row[0] else None
        
        view = JobList(interaction, current_job_id=current_job_id, page=1) 
        embed = await view.get_embed()
                
        await interaction.response.send_message(embed=embed, view=view)
        await DatabaseManager.update_cmd_used(interaction.user.id)

    async def work_start(self, interaction: discord.Interaction):
        if not await UserManager.user_exists(interaction.user.id):
            await get_started(interaction, interaction.user.id)
            return

        current_time = datetime.datetime.now()
        async with aiosqlite.connect("database.db") as db:
            cursor = await db.cursor()
            await cursor.execute("SELECT job FROM users WHERE user_id=?", (interaction.user.id,))
            job_row = await cursor.fetchone()
            
            if not job_row or not job_row[0]:
                await interaction.response.send_message(embed=discord.Embed(
                    title="No job found", description="You don't have a job yet. Use `/work apply` to get one!", color=discord.Color.red()), ephemeral=True)
                return

            job_id = job_row[0]
            job = await JobManager.get_job(job_id)
            
            if not job:
                await interaction.response.send_message(embed=discord.Embed(
                    title="Job not found", description="Your job could not be found. Please contact an admin.", color=discord.Color.red()), ephemeral=True)
                return

        # Load the bonus question before claiming the shift, so an error here doesn't cost the cooldown
        quiz_category = next(
            (category for category, rank in job.required_knowledge.items() if KnowledgeManager.KNOWLEDGE_THRESHOLDS[rank.lower()]),
            None
        )
        question = None

        if quiz_category:
            async with aiofiles.open("data/study_questions.json", "r", encoding="UTF-8") as file:
                questions = [q for q in json.loads(await file.read()) if q["category"] == quiz_category]

            if questions:
                question = random.choice(questions)

        # The cooldown starts here and not when the question is answered
        if not await JobManager.claim_shift(interaction.user.id, job, current_time):
            async with aiosqlite.connect("database.db") as db:
                cursor = await db.execute("SELECT job FROM last_used WHERE user_id=?", (interaction.user.id,))
                last_shift = datetime.datetime.strptime((await cursor.fetchone())[0], "%Y-%m-%d %H:%M:%S.%f")

            timestamp = int((last_shift + datetime.timedelta(minutes=job.cooldown)).timestamp())
            embed = discord.Embed(
                title="⏰ Work Cooldown",
                description=f"You need to wait before your next shift!\nNext available: <t:{timestamp}:R>",
                color=discord.Color.red()
            )
            await interaction.response.send_message(embed=embed)
            return

        next_shift = current_time + datetime.timedelta(minutes=job.cooldown)

        if question:
            answer_choices = question["options"]
            view = WorkQuiz(interaction, job, answer_choices, question["correct"], int(job.salary * 0.20), next_shift)
            embed = discord.Embed(
                title=f"🧑‍💼 Work Shift: {job.name}",
                description=f"Answer this question from your required knowledge category (**{quiz_category.capitalize()}**) for a **bonus**!\n\n❓ {question['question']}",
                color=discord.Color.from_str("#607bff")
            )
            embed.add_field(
                name="Options",
                value=f"A) {answer_choices[0]}\nB) {answer_choices[1]}\nC) {answer_choices[2]}\nD) {answer_choices[3]}",
                inline=False
            )
            await interaction.response.send_message(embed=embed, view=view)
            return

        await EconomyManager.add_money(interaction.user.id, job.salary)

        embed = discord.Embed(
            title="Work Shift Complete!",
            description=f"You worked as a **{job.name}** and earned **{job.salary:,}$**!",
            color=discord.Color.green()
        )
        embed.add_field(name="Next shift available", value=f"<t:{int(next_shift.timestamp())}:R>", inline=True)

        await interaction.response.send_message(embed=embed)
        await DatabaseManager.update_cmd_used(interaction.user.id)
