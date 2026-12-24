import datetime

import aiosqlite
import discord

from managers.database import DatabaseManager
from managers.economy import EconomyManager
from managers.jobs import JobManager
from managers.knowledge import KnowledgeManager
from managers.level import LevelManager


class JobResign(discord.ui.View):
    def __init__(self, interaction):
        super().__init__()
        self.interaction = interaction

    @discord.ui.button(label="Resign", style=discord.ButtonStyle.danger)
    async def resign(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.interaction.user.id:
            await interaction.response.send_message("You are not the player.", ephemeral=True, delete_after=5.0)
            return

        now = datetime.datetime.now()
        cooldown_until = now + datetime.timedelta(days=1)
        cooldown_str = cooldown_until.strftime("%Y-%m-%d %H:%M:%S.%f")
        
        async with aiosqlite.connect("database.db") as db:
            cursor = await db.cursor()
            await cursor.execute("UPDATE users SET job=NULL WHERE user_id=?", (interaction.user.id,))
            await cursor.execute("UPDATE last_used SET resign_cooldown=?, job=NULL WHERE user_id=?", (cooldown_str, interaction.user.id))
            await db.commit()

        embed = discord.Embed(title="Job resignation successful", description="You have successfully resigned from your job.", color=discord.Color.orange())
        embed.set_footer(text="If you want to apply for a new job, use /work apply")
        await interaction.response.edit_message(embed=embed, view=None)


class WorkQuiz(discord.ui.View):
    """Bonus question of a work shift. The cooldown is already set when this view is sent."""

    def __init__(self, interaction, job, answer_choices, answer, bonus, next_shift, *, timeout=25):
        super().__init__(timeout=timeout)
        self.interaction = interaction
        self.job = job
        self.answer = answer
        self.bonus = bonus
        self.next_shift = next_shift
        self.finished = False

        for choice in answer_choices:
            button = discord.ui.Button(label=choice, style=discord.ButtonStyle.primary)
            button.callback = self.handle_choice(choice)
            self.add_item(button)

    def handle_choice(self, choice):
        async def answer_question(interaction: discord.Interaction):
            if choice == self.answer:
                description = (
                    f"**Salary:** `{self.job.salary:,}$`\n"
                    f"**Bonus:** `{self.bonus:,}$`\n"
                    f"**Total:** `{self.job.salary + self.bonus:,}$`\n\n"
                    f"You worked as a **{self.job.name}** and earned extra for answering the quiz correctly!"
                )
                await self.finish(interaction, description, discord.Color.green(), bonus=self.bonus)
            else:
                await self.finish(interaction, self.salary_text("❌ You answered the quiz incorrectly and received no bonus."))

        return answer_question

    def salary_text(self, reason):
        return f"You worked as a **{self.job.name}** and earned **{self.job.salary:,}$**.\n\n{reason}"

    async def finish(self, interaction, description, color=None, bonus=0):
        """Pays the shift exactly once. interaction is None if the quiz timed out."""
        if interaction and interaction.user.id != self.interaction.user.id:
            await interaction.response.send_message("You are not the player.", ephemeral=True, delete_after=5.0)
            return

        if self.finished:
            if interaction:
                await interaction.response.defer()
            return

        self.finished = True
        self.stop()

        user_id = self.interaction.user.id
        await EconomyManager.add_money(user_id, self.job.salary + bonus)
        await DatabaseManager.update_cmd_used(user_id)

        embed = discord.Embed(title="Work Shift Complete!", description=description, color=color or discord.Color.yellow())
        embed.add_field(name="Next shift available", value=f"<t:{int(self.next_shift.timestamp())}:R>", inline=True)

        if interaction:
            await interaction.response.edit_message(embed=embed, view=None)
        else:
            await self.interaction.edit_original_response(embed=embed, view=None)

    async def on_timeout(self):
        await self.finish(None, self.salary_text("⏰ Time's up! You received no bonus."))

    @discord.ui.button(label="No Bonus", style=discord.ButtonStyle.secondary, emoji="❌", row=2)
    async def no_bonus(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.finish(interaction, self.salary_text("⏭ You skipped the bonus question."))


class JobList(discord.ui.View):
    def __init__(self, interaction, current_job_id=None, page=1, timeout=300):
        super().__init__(timeout=timeout)
        self.interaction = interaction
        self.current_job_id = current_job_id
        self.cur_page = page
        
    async def get_embed(self):
        self.jobs = await JobManager.get_all_jobs()

        user_level, _ = await LevelManager.get_lvl_exp(self.interaction.user.id)
        user_knowledge = await KnowledgeManager.get_knowledge(self.interaction.user.id)

        total_pages = max(1, (len(self.jobs)+3)//4)
            
        embed = discord.Embed(title="Available Jobs", description="Here are the jobs you can apply for:", color=discord.Color.from_str("#607bff"))
        embed.set_footer(text=f"Page {self.cur_page}/{total_pages} | Use /work apply to apply for a job")
        start_idx = (self.cur_page - 1) * 4
        end_idx = start_idx + 4

        for job in self.jobs[start_idx:end_idx]:
            requirements_list = []
            requirements_met = True

            # get level requirement
            requirement_str = f"\n ┌─ Level: `{job.required_level}`"
            if user_level >= job.required_level:
                requirement_str += " - `✅`"
            else:
                requirement_str += " - `❌`"     
                requirements_met = False

            requirements_list.append(requirement_str)


            # get knowledge requirements
            for category, required_rank in job.required_knowledge.items():
                display_req = required_rank.capitalize()
                requirement_str = f" ├─ Knowledge in `{category.capitalize()}`: `{display_req}`"
                
                numeric_req = KnowledgeManager.KNOWLEDGE_THRESHOLDS.get(required_rank, 0)
                user_knowledge_value = user_knowledge.get(category, 0)

                if user_knowledge_value >= numeric_req:
                    requirement_str += " - `✅`"
                else:
                    requirement_str += " - `❌`"    
                    requirements_met = False

                requirements_list.append(requirement_str)
                

            requirements = "\n".join(requirements_list) if requirements_list else "None"
            cooldown = f"Cooldown: `{job.cooldown} min`"

            req_met = "└─ `✅` Available" if requirements_met else "└─ `❌` Not available"

            if job.job_id == self.current_job_id:
                req_met = "└─ `🟦` Current Employment" 

            embed.add_field(
                name=f"{job.name}",
                value=(
                    f"💰 Salary: `{job.salary:,}$`\n"
                    f"⏰ {cooldown}\n"
                    f"📋 Requirements: {requirements}\n"
                    f"{req_met}"),
                inline=False
            )
            
        return embed

    async def on_timeout(self):
        try:
            embed = await self.get_embed()
            await self.interaction.edit_original_response(embed=embed, view=None)
        except Exception:
            pass

    @discord.ui.button(emoji="⏮", style=discord.ButtonStyle.secondary, disabled=False)
    async def first_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.interaction.user.id != interaction.user.id:
            await interaction.response.send_message(f"Only {self.interaction.user.name} can use these buttons", ephemeral=True)
            return
       
        self.cur_page = 1

        view = JobList(self.interaction, self.current_job_id, self.cur_page)
        embed = await view.get_embed()
        await interaction.response.edit_message(embed=embed, view=view)

    @discord.ui.button(emoji="◀", style=discord.ButtonStyle.secondary, disabled=False)
    async def previous_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.interaction.user.id != interaction.user.id:
            await interaction.response.send_message(f"Only {self.interaction.user.name} can use these buttons", ephemeral=True)
            return
       
        if self.cur_page > 1:
            self.cur_page -= 1

            view = JobList(self.interaction, self.current_job_id, self.cur_page)
            embed = await view.get_embed()
            await interaction.response.edit_message(embed=embed, view=view)
       
        else:
            await interaction.response.defer()

    @discord.ui.button(emoji="▶", style=discord.ButtonStyle.secondary, disabled=False)
    async def next_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.interaction.user.id != interaction.user.id:
            await interaction.response.send_message(f"Only {self.interaction.user.name} can use these buttons", ephemeral=True)
            return
       
        total_pages = max(1, (len(self.jobs)+3)//4)
       
        if self.cur_page < total_pages:
            self.cur_page += 1

            view = JobList(self.interaction, self.current_job_id, self.cur_page)
            embed = await view.get_embed()
            await interaction.response.edit_message(embed=embed, view=view)
       
        else:
            await interaction.response.defer()

    @discord.ui.button(emoji="⏭", style=discord.ButtonStyle.secondary, disabled=False)
    async def last_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.interaction.user.id != interaction.user.id:
            await interaction.response.send_message(f"Only {self.interaction.user.name} can use these buttons", ephemeral=True)
            return
        
        total_pages = max(1, (len(self.jobs)+3)//4)
        self.cur_page = total_pages

        view = JobList(self.interaction, self.current_job_id, self.cur_page)
        embed = await view.get_embed()
        await interaction.response.edit_message(embed=embed, view=view)
