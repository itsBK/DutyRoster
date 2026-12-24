"""Scheduling algorithm for duty roster planning."""
from datetime import date, timedelta
from typing import List, Dict, Tuple
import random
from calendar import monthrange
from database import Database, DayType


class Scheduler:

    class WorkerProfile:

        def __init__(self):
            self.assignedCount = 0
            self.dayoffsCount = 0
            self.weekend1Assigned = False
            self.weekend2Assigned = False
            self.preferredShiftAssigned = True
            self.currentPriority = 1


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
    def workAndDayoffs(year: int, month: int) -> Tuple[int, int]:
        """:return: (workdaysCount, dayoffsCount) NOT including holidays"""
        startday, numOfDays = monthrange(year, month)
        dayoffsCount = numOfDays // 7 * 2
        remaining = numOfDays % 7

        if remaining > 0:
            for i in range(remaining):
                if (startday + i) % 7 >= 5:
                    dayoffsCount += 1

        return numOfDays - dayoffsCount, dayoffsCount

    @staticmethod
    def groupDays(days: List[date]) -> List[Tuple[int, date, date]]:
        """
        Group consecutive days together and get first and last date of every group.

        :param: :days: (must be sorted)
        :return: list of (daycount, first, last) tuples
        """
        groups = []
        start = last = None
        count = 0

        for current in days:
            if start is None:
                start = current
            elif current - last != timedelta(days=1):
                groups.append((count, start, last))
                start = current
                count = 0

            last = current
            count += 1

        if start is not None:
            groups.append((count, start, last))

        return groups

    @staticmethod
    def groupVacationWeeks(vacationGroups: List[Tuple[int, date, date]]):
        """
        Combine consecutive vacation weeks into a bigger group without counting weekends

        :param: :vacationGroups: list of (daycount, first, last) tuples
        :return: list of (daycount, first, last) tuples
        """
        groups = []
        lastCount = 0
        lastCount = lastStart = lastEnd = None
        for count, start, end in vacationGroups:
            if not lastCount or not lastStart or not lastEnd:
                lastCount = count
                lastStart = start
                lastEnd = end
                continue
    
            if (start - lastEnd).days == 3 and (lastEnd.weekday() == 4) and (start.weekday() == 0):
                lastCount += count
                lastEnd = end
    
            else:
                groups.append((
                    lastCount,
                    lastStart,
                    lastEnd
                ))
                lastCount = count
                lastStart = start
                lastEnd = end
    
        if lastStart:
            groups.append((lastCount, lastStart, lastEnd))
        return groups

    @staticmethod
    def calculateDayoffsForVacation(vacationDays: List[date]) -> List[date]:
        """
        Calculate dayoffs before/after consecutive vacation days.<br>
        Vacation of 2-3 days gives a day before and after.<br>
        Vacation of 4-5 days gives 2 days before and after.<br>
        Vacation of 5+ days gives 2 dayoffs for each 5 days of vacation + 1-2 dayoffs.

        :param vacationDays: list of all vacation days.<br>
                        (<b>WARNING:</b> must be weekdays only)
        :return: a list of dayoffs only. It may be empty
        """

        dayoffs = set()    # must be a Set to avoid duplicates
        lastEnd = None
        for vacation_length, start, end in Scheduler.groupDays(vacationDays):
            # Check if vacation length within a week to calculate dayoffs
            if vacation_length >= 4:
                dayoffsCount = 2
            elif vacation_length >= 2:
                dayoffsCount = 1
            else:
                dayoffsCount = 0

            # Add dayoffs before and after each vacation week
            for i in range(1, dayoffsCount + 1):
                day_before = start - timedelta(days=i)
                day_after = end + timedelta(days=i)
                dayoffs.add(day_before)
                dayoffs.add(day_after)

            # on the off-chance that a friday and a monday are picked as vacation
            # the weekend in-between will be set as free too
            if lastEnd and start - lastEnd == timedelta(days=3):
                dayoffs.add(lastEnd + timedelta(days=1))
                dayoffs.add(lastEnd + timedelta(days=2))
            lastEnd = end

        dayoffs = list(dayoffs)
        dayoffs.sort()
        return dayoffs

    def getWorkerAbsences(self, workerId: int, fromDate: date | None = None) -> List[Dict]:
        """
        Get grouped planned absences (sick, vacation, special vacation) for a worker.
        Consecutive absence workdays are grouped together; only first and last date
        plus the number of planned days are returned (weekends within a range are excluded
        from the count).

        :param fromDate: if set, only absence days on or after this date are considered
                         (e.g. today for upcoming absences only)
        """
        cursor = self.db.conn.cursor()
        rows = cursor.execute("""SELECT date, type FROM schedule
            WHERE workerId = ? AND type IN (?, ?, ?)
            ORDER BY date""",
            (workerId, DayType.SICK, DayType.VACATION, DayType.SPECIAL_VACATION)).fetchall()

        absenceDaysByType: Dict[DayType, List[date]] = {
            DayType.SICK: [],
            DayType.VACATION: [],
            DayType.SPECIAL_VACATION: []
        }
        for row in rows:
            absenceDay = date.fromisoformat(row["date"])
            if fromDate is not None and absenceDay < fromDate:
                continue
            absenceDaysByType[DayType(row["type"])].append(absenceDay)

        absences = []
        for absenceType, days in absenceDaysByType.items():
            groups = self.groupDays(days)

            if absenceType in [DayType.VACATION, DayType.SPECIAL_VACATION]:
                groups = Scheduler.groupVacationWeeks(groups)

            for dayCount, start, end in groups:
                absences.append({
                    'type': int(absenceType),
                    'start': start.isoformat(),
                    'end': end.isoformat(),
                    'days': dayCount
                })

        absences.sort(key=lambda a: (a['start'], a['end']))
        return absences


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

    def generateSchedule(self, year: int, month: int) -> Dict[int, Dict]:
        """
        Generate schedule for the month.
        Returns dict of worker_id -> {status: 'ok'|'error', unassigned_days: int}
        """
        workers = self.db.getWorkers()
        shifts = self.db.getShifts()
        days = self.getListOfDays(year, month)

        # Cannot schedule without shifts
        if not shifts:
            results = {}
            for worker in workers:
                results[worker.id] = {'status': 'error', 'unassigned_days': len(days)}
            return results

        # Clear previous auto-generated schedule (keep overrides)
        startDate = days[0]
        endDate = days[-1]
        cursor = self.db.conn.cursor()
        cursor.execute('''DELETE FROM schedule WHERE date BETWEEN (? AND ?) AND overrideBy = ?''',
                       (startDate.isoformat(), endDate.isoformat(), Database.Schedule.OverrideBy.NONE))
        self.db.conn.commit()

        # For each day, schedule workers
        for day in days:
            dayType = Database.Shift.ShiftDayType.weekday(day)

            for worker in workers:
                day_iso = day.isoformat()

                # Skip if:
                # 1. Vacation set.
                # 2. already scheduled by user override
                # 3. already set as off because of Vacation
                cursor.execute('SELECT id, shiftId FROM schedule WHERE workerId = ? AND date = ? AND overrideBy != ?',
                               (worker.id, day_iso, Database.Schedule.OverrideBy.NONE))
                row = cursor.fetchone()
                if row:
                    continue

                #TODO: continue here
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
