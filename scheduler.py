"""Scheduling algorithm for duty roster planning."""
from datetime import date, timedelta
from typing import List, Dict, Tuple
import random
from calendar import monthrange
from database import Database, DayType


class Scheduler:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def getListOfDays(year: int, month: int) -> List[date]:
        """Get all dates in a month."""
        start = date(year, month, 1)
        end = date(year, month, monthrange(year, month)[1])

        days = []
        current = start
        while current <= end:
            days.append(current)
            current += timedelta(days=1)
        return days

    #TODO: include holidays
    @staticmethod
    def workAndOffDays(year: int, month: int) -> Tuple[int, int]:
        """:return: (workdaysCount, offdaysCount) NOT including holidays"""
        startday, numOfDays = monthrange(year, month)
        offDaysCount = numOfDays // 7 * 2
        remaining = numOfDays % 7

        if remaining > 0:
            for i in range(remaining):
                if (startday + i) % 7 >= 5:
                    offDaysCount += 1

        return numOfDays - offDaysCount, offDaysCount

    #TODO: test it more to be sure (test script testing/testingOffDays.py)
    @staticmethod
    def calculateOffdaysForVacation(vacationDays: List[date]) -> List[date]:
        """
        Calculate off days before/after consecutive vacation days.<br>
        Vacation of 2-3 days gives a day before and after.<br>
        Vacation of 4-5 days gives 2 days before and after.<br>
        Vacation of 5+ days gives 2 days off for each 5 days of vacation + 1-2 days off.

        :param vacationDays: list of all vacation days.<br>
                        (<b>WARNING:</b> must be weekdays only)
        :return: a list of off days only. It may be empty
        """
        def groupVacationWeeks(vacationDays: List[date]) -> List[Tuple[date, date]]:
            """group consecutive vacation days together and get first and last date of every group"""
            groups = []
            start = last = None

            for current in vacationDays:
                if start is None:
                    start = current
                elif current - last != timedelta(days=1):
                    groups.append((start, last))
                    start = current

                last = current

            if start is not None:
                groups.append((start, last))

            return groups

        off_days = set()    # must be a Set to avoid duplicates
        lastEnd = None
        for start, end in groupVacationWeeks(vacationDays):
            # Check if vacation days within a week to calculate off days
            vacation_length = (end - start).days + 1
            if vacation_length >= 4:
                days = 2
            elif vacation_length >= 2:
                days = 1
            else:
                days = 0

            # Add days off before and after each vacation week
            for i in range(1, days + 1):
                day_before = start - timedelta(days=i)
                day_after = end + timedelta(days=i)
                off_days.add(day_before)
                off_days.add(day_after)

            # on the off-chance that a friday and a monday are picked as vacation
            # the weekend in-between will be set as free too
            if lastEnd and start - lastEnd == timedelta(days=3):
                off_days.add(lastEnd + timedelta(days=1))
                off_days.add(lastEnd + timedelta(days=2))
            lastEnd = end

        off_days = list(off_days)
        off_days.sort()
        return off_days



    def isVacationDay(self, workerId: int, day: date) -> bool:
        """Check if a worker is on vacation on a given day."""
        cursor = self.db.conn.cursor()
        row = cursor.execute("SELECT type FROM schedule WHERE workerId = ? AND date = ?", (workerId, day.isoformat())).fetchone()
        return row and row["type"] == DayType.VACATION

    def getWorkerVacation(self, workerId: int, monthStart: date, monthEnd: date) -> List[date]:
        """:return: a list of date for a given month"""
        cursor = self.db.conn.cursor()
        rows = cursor.execute("""SELECT date FROM schedule
            WHERE workerId = ? AND (type IN (?, ?)) AND (date BETWEEN ? AND ?)""",
            (workerId, DayType.SPECIAL_VACATION, DayType.VACATION,
             monthStart.isoformat(), monthEnd.isoformat())).fetchall()

        if not rows:
            return []

        vacationDays = []
        for row in rows:
            vacationDays.append(date.fromisoformat(row["date"]))

        return vacationDays

    #TODO: continue here
    def get_weekday_count(self, day: date, month_days: List[date]) -> int:
        """Count how many work days this week for a given date."""
        # Find Monday of this week
        week_start = day - timedelta(days=day.weekday())
        # Find Friday of this week
        week_end = week_start + timedelta(days=4)

        count = 0
        for d in month_days:
            if week_start <= d <= week_end:
                count += 1
        return count

    def generateSchedule(self, year: int, month: int) -> Dict[int, Dict]:
        """
        Generate schedule for the month.
        Returns dict of worker_id -> {status: 'ok'|'error', unassigned_days: int}
        """
        workers = self.db.get_workers()
        shifts = self.db.get_shifts()
        month_days = self.get_days_in_month(year, month)

        if not shifts:
            # Cannot schedule without shifts
            results = {}
            for worker in workers:
                results[worker['id']] = {'status': 'error', 'unassigned_days': len(month_days)}
            return results

        # Clear previous auto-generated schedule (keep user overrides)
        start_date = date(year, month, 1)
        end_date = month_days[-1]
        cursor = self.db.conn.cursor()
        cursor.execute('DELETE FROM schedule WHERE date >= ? AND date <= ? AND user_override = 0',
                       (start_date.isoformat(), end_date.isoformat()))
        self.db.conn.commit()

        # For each day, schedule workers
        for day in month_days:
            day_type = 'weekday' if day.weekday() < 5 else 'weekend'

            for worker in workers:
                worker_id = worker['id']
                date_str = day.isoformat()

                # Skip if already scheduled by user override
                cursor.execute('SELECT id, shift_id FROM schedule WHERE worker_id = ? AND date = ?',
                               (worker_id, date_str))
                row = cursor.fetchone()
                if row:
                    continue

                # Check vacation
                if self.is_vacation_day(worker, day):
                    self.db.set_schedule_entry(worker_id, date_str, None, 'vacation')
                    continue

                # Check vacation off days
                off_days = self.get_vacation_off_days(worker, month_days)
                if day in off_days:
                    self.db.set_schedule_entry(worker_id, date_str, None, 'off')
                    continue

                # Check consecutive work days (max 5 per week)
                week_start = day - timedelta(days=day.weekday())
                week_end = week_start + timedelta(days=4)

                cursor.execute('''
                    SELECT COUNT(*) FROM schedule
                    WHERE worker_id = ? AND date >= ? AND date <= ? AND status = 'working'
                ''', (worker_id, week_start.isoformat(), week_end.isoformat()))
                work_days_this_week = cursor.fetchone()[0]

                if work_days_this_week >= 5:
                    # Worker already worked 5 days this week
                    self.db.set_schedule_entry(worker_id, date_str, None, 'off')
                    continue

                # Check if worker prefers to be off (based on work_days_per_month)
                # This is a simplified heuristic
                days_worked_this_month = 0
                cursor.execute('''
                    SELECT COUNT(*) FROM schedule
                    WHERE worker_id = ? AND date >= ? AND date <= ? AND status = 'working'
                ''', (worker_id, start_date.isoformat(), day.isoformat()))
                days_worked_this_month = cursor.fetchone()[0]

                # Target days per week based on monthly target
                target_weekly = (worker['work_days_per_month'] or 20) / 4.33

                # Assign shift based on preference or random
                shift_id = None
                if worker['shift_preference']:
                    cursor.execute('SELECT id FROM shifts WHERE name = ?', (worker['shift_preference'],))
                    shift_row = cursor.fetchone()
                    if shift_row:
                        shift_id = shift_row['id']

                if not shift_id:
                    # Pick a shift (round-robin or random)
                    shift_id = random.choice(shifts)['id']

                if shift_id:
                    self.db.set_schedule_entry(worker_id, date_str, shift_id, 'working')

        # Validate and report
        return self.validate_schedule(year, month)

    def validateSchedule(self, year: int, month: int) -> Dict[int, Dict]:
        """Validate the current schedule and return status for each worker."""
        workers = self.db.getWorkers()
        month_days = self.getListOfDays(year, month)
        schedule = self.db.getSchedule(year, month)
        results = {}

        for worker in workers:
            worker_schedule = schedule.getEntriesBy(worker.id)

            unassigned = 0
            for day in month_days:
                date_str = day.isoformat()
                if date_str not in worker_schedule.keys():
                    unassigned += 1

            if unassigned > 0:
                results[worker.id] = {'status': 'error', 'unassigned_days': unassigned}
            else:
                results[worker.id] = {'status': 'ok', 'unassigned_days': 0}

        return results
