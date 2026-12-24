import datetime
import json
from typing import Dict, List, Optional

import aiosqlite

from models.job import Job


class JobManager:
    jobs: Dict[str, Dict] = {}
    
    @classmethod
    async def load_all(cls):
        path = "data/jobs.json"
        
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            for job_data in data:
                job_id = str(job_data["job_id"])
                cls.jobs[job_id] = job_data

        except json.JSONDecodeError as e:
            print(f"[ERROR] Error in {path}: {e}")  
        except Exception as e:
            print(f"[ERROR] Could not load {path}: {e}")
            
        print("Successfully loaded all jobs!")
     
    
    @classmethod
    async def get_job(cls, job_id: str) -> Optional[Job]:
        job_dict = cls.jobs.get(job_id)
        
        if job_dict:
            return Job(
                job_id = job_dict["job_id"],
                name = job_dict["name"],
                salary = job_dict["salary"],
                cooldown = job_dict["cooldown"],
                required_level = job_dict["required_level"],
                required_knowledge =job_dict["required_knowledge"]
            )
        return None
    
    @classmethod
    async def get_all_jobs(cls) -> List[Job]:
        """Returns all available jobs"""
        return [await cls.get_job(job["job_id"]) for job in cls.jobs.values()]

    @staticmethod
    async def claim_shift(user_id: int, job: Job, now: datetime.datetime) -> bool:
        """Starts the cooldown if a shift is available. Returns False if the user is still on cooldown.

        Check and update happen in one statement, so parallel /work start calls can't both claim a shift.
        """
        time_format = "%Y-%m-%d %H:%M:%S.%f"
        latest_allowed = now - datetime.timedelta(minutes=job.cooldown)

        async with aiosqlite.connect("database.db") as db:
            cursor = await db.execute(
                "UPDATE last_used SET job=? WHERE user_id=? AND (job IS NULL OR job<=?)",
                (now.strftime(time_format), user_id, latest_allowed.strftime(time_format))
            )
            await db.commit()
            return cursor.rowcount == 1
