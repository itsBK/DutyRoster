"""Database models and operations using SQLite."""
from enum import IntEnum
import sqlite3
from datetime import date
from calendar import monthrange
from typing import List, Dict, Optional


#TODO: check every possible IntegrityError in all inserts/update (like addWorkerShift). Mostly only tables containing foreign keys

class DayType(IntEnum):
    OFF = 0
    WORKING = 1
    SICK = 2
    VACATION = 3
    SPECIAL_VACATION = 4

    def __str__(self) -> str:
        match self:
            case DayType.OFF:
                return 'Off'
            case DayType.WORKING:
                return 'Working'

            case DayType.SICK:
                return 'Sick'

            case DayType.VACATION:
                return 'Vacation'
            case DayType.SPECIAL_VACATION:
                return 'Special vacation'

    #TODO: per-language display
    def displayed(self) -> str:
        match self:
            case DayType.OFF:
                return 'X'
            case DayType.WORKING:
                return 'Working'

            case DayType.SICK:
                return 'K'

            case DayType.VACATION:
                return 'U'
            case DayType.SPECIAL_VACATION:
                return 'SU'


class Database:

    class User:
        class UserType(IntEnum):
            NORMAL = 0
            MODERATOR = 1
            ADMIN = 2
            MASTER = 3

        def __init__(self, dbRow: Dict):
            self.id: int = dbRow["id"]
            self.username: str = dbRow["username"]
            self.passwordHash: str = dbRow["passwordHash"]
            self.type: Database.User.UserType = dbRow["type"]
            self.initPasswordChanged: bool = (dbRow["initPasswordChanged"] == 1)
            self.createdAt: str = dbRow["createdAt"]

        @staticmethod
        def initTable(cursor: sqlite3.Cursor):
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    passwordHash TEXT NOT NULL,
                    type INTEGER DEFAULT 0,           -- 0:normal, 1:moderator, 2:admin
                    initPasswordChanged INTEGER DEFAULT 0,  -- boolean
                    createdAt TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')


    class Shift:
        class ShiftType(IntEnum):
            UNDEFINED = 0
            EARLY = 1
            MIDDLE = 2
            LATE = 3
            SPECIAL = 4

            def __str__(self) -> str:
                match self:
                    case self.UNDEFINED:
                        return 'undefined'
                    case self.EARLY:
                        return 'early'
                    case self.MIDDLE:
                        return 'middle'
                    case self.LATE:
                        return 'late'
                    case self.SPECIAL:
                        return 'special'

        class ShiftDayType(IntEnum):
            UNDEFINED = 0
            WEEKDAY = 1
            WEEKEND = 2
            BOTH = 3

            def __str__(self) -> str:
                match self:
                    case self.UNDEFINED:
                        return 'undefined'
                    case self.WEEKDAY:
                        return 'weekday'
                    case self.WEEKEND:
                        return 'weekend'
                    case self.BOTH:
                        return 'both'


        def __init__(self, dbRow: Dict):
            self.id: int = dbRow["id"]
            self.name: str = dbRow["name"]
            self.startTime: str = dbRow["startTime"]
            self.endTime: str = dbRow["endTime"]
            self.shiftType: Database.Shift.ShiftType = dbRow["shiftType"]
            self.dayType: Database.Shift.ShiftDayType = dbRow["dayType"]

        @staticmethod
        def initTable(cursor: sqlite3.Cursor):
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS shifts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    startTime TEXT NOT NULL,
                    endTime TEXT NOT NULL,
                    shiftType INTEGER NOT NULL,         -- 0:undefined, 1:early, 2:middle, 3:late, 4:special
                    dayType INTEGER NOT NULL            -- 0:undefined, 1:weekday, 2:weekend, 3:both
                )
            ''')


    class WorkerCategory:
        def __init__(self, dbRow: Dict):
            self.id: int = dbRow["id"]
            self.name: str = dbRow["name"]
            self.hours: int = dbRow["hours"]
            self.perWeek: bool = (dbRow["perWeek"] == 1)

        @staticmethod
        def initTable(cursor: sqlite3.Cursor):
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS workerCategories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    hours INTEGER NOT NULL,
                    perWeek INTEGER DEFAULT 1           -- boolean: 1:week, 0:month
                )
            ''')


    class WorkerShift:
        """only initalize using Worker.getShifts() method """
        def __init__(self, dbRow: Dict):
            self.workerId: int = dbRow["workerId"]
            self.shiftId: int = dbRow["shiftId"]
            self.force: bool = dbRow["force"] == 1
            self.preferred: bool = dbRow["preferred"] == 1
            self.shift = Database.Shift(dbRow)

        @staticmethod
        def initTable(cursor: sqlite3.Cursor):
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS workerShifts (
                    workerId INTEGER NOT NULL,
                    shiftId INTEGER NOT NULL,
                    force INTEGER DEFAULT 0,            -- boolean, true when the admin forces this shift to be assigned (when appicable)
                    preferred INTEGER DEFAULT 0,        -- boolean, true when the worker desires this shift

                    PRIMARY KEY(workerId, shiftId),
                    FOREIGN KEY(workerId) REFERENCES workers(id),
                    FOREIGN KEY(shiftId) REFERENCES shifts(id)
                )
            ''')


    class Worker:
        def __init__(self, dbRow: Dict):
            self.id: int = dbRow["id"]
            self.employeeNumber: int = dbRow["employeeNumber"]
            self.name: str = dbRow["name"]
            self.workerCategoryId: int = dbRow["workerCategoryId"]
            self.createdAt: str = dbRow["createdAt"]

            self.workerShifts: List[Database.WorkerShift] = []


        def getShifts(self, cursor: sqlite3.Cursor) -> List[Database.WorkerShift]:
            if self.workerShifts:
                return self.workerShifts
            
            result = cursor.execute('''
                    SELECT ws.*, s.id, s.name, s.startTime, s.endTime, s.shiftType, s.dayType
                    FROM workerShifts ws
                    LEFT JOIN shifts s
                    ON ws.shiftId = s.id
                    WHERE ws.workerId = ?
                    ORDER BY s.shiftType, s.startTime''', (self.id,)).fetchall()
            self.workerShifts = [Database.WorkerShift(row) for row in result]
            return self.workerShifts


        @staticmethod
        def initTable(cursor: sqlite3.Cursor):
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS workers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    employeeNumber INTEGER DEFAULT 0,
                    name TEXT NOT NULL,
                    workerCategoryId INTEGER NOT NULL,
                    createdAt TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                    FOREIGN KEY(workerCategoryId) REFERENCES workerCategories(id)
                )
            ''')


    class Schedule:
        class OverrideBy(IntEnum):
            NONE = 0
            DAYOFF_VACATION = 1
            """dayoff set by vacation calculation.<br>
            <b>INFO:</b> can be erased by Scheduler if dayoffs are more than allowed within a month"""
            USER = 2
            """vacation days and forced shifts are user-override"""

        class Entry:
            def __init__(self, dbRow: Dict):
                self.id: int = dbRow["id"]
                self.workerId : int = dbRow["workerId"]
                self.date : date = date.fromisoformat(dbRow["date"])
                self.type: DayType = DayType(dbRow["type"])
                self.shiftId: int = dbRow["shiftId"]
                self.overrideBy: Database.Schedule.OverrideBy = dbRow["overrideBy"]

        class StaffingRequirements:
            def __init__(self, dbRows: List[Dict]):
                self.entries: Dict[Database.Shift.ShiftType, int] = {}
                for dbRow in dbRows:
                    self.entries[Database.Shift.ShiftType(dbRow["shiftType"])] = int(dbRow["workersNeeded"])

            @staticmethod
            def initTable(cursor: sqlite3.Cursor):
            # Staffing requirements table
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS staffingRequirements (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        shiftType INTEGER UNIQUE DEFAULT 0,        -- 0:undefined, 1:early, 2:middle, 3:late, 4:special
                        workersNeeded INTEGER NOT NULL
                    )
                ''')

        def __init__(self, cursor: sqlite3.Cursor, year: int, month: int):
            startDate = date(year, month, 1)
            _, days_in_month = monthrange(year, month)
            endDate = date(year, month, days_in_month)

            result = cursor.execute('''
                SELECT scd.*,
                    w.name as workerName, w.employeeNumber as employeeNumber, w.workerCategoryId,
                    sh.name as shiftName, sh.startTime as shiftStart, sh.endTime as shiftEnd,
                    wCtg.name as categoryName, wCtg.hours as categoryHours, wCtg.perWeek as isHoursPerWeek
                FROM schedule scd
                JOIN workers w ON scd.workerId = w.id
                LEFT JOIN shifts sh ON scd.shiftId = sh.id
                LEFT JOIN workerCategories wCtg ON w.workerCategoryId = wCtg.id
                WHERE scd.date >= ? AND scd.date <= ?
                ORDER BY scd.date, w.workerCategoryId, workerName
            ''', (startDate.isoformat(), endDate.isoformat()))
        
            self._data: Dict[int, Dict[str, Database.Schedule.Entry]] = {}
            for entry in result.fetchall():
                workerId = entry['workerId']
                if workerId not in self._data:
                    self._data[workerId] = {}
                self._data[workerId][entry['date']] = Database.Schedule.Entry(entry)

        def getEntriesBy(self, workerId: int) -> Dict[str, Entry]:
            if workerId not in self._data.keys():
                return {}
            return self._data[workerId]

        @staticmethod
        def initTable(cursor: sqlite3.Cursor):
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS schedule (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workerId INTEGER NOT NULL,
                    date DATE NOT NULL,
                    type INTEGER DEFAULT 0,             -- 0:off, 1:working, 2:sick, 3:vacation, 4:specialVacation
                    shiftId INTEGER DEFAULT NULL,
                    overrideBy INTEGER DEFAULT 0,       -- 0:none, 1:dayoff_vacation, 2:user
        
                    UNIQUE(workerId, date),
                    FOREIGN KEY(workerId) REFERENCES workers(id),
                    FOREIGN KEY(shiftId) REFERENCES shifts(id)
                )
            ''')

            Database.Schedule.StaffingRequirements.initTable(cursor)



    def __init__(self, path: str):
        self.path = path
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.init_tables()

    def init_tables(self):
        """Create all tables if they don't exist."""
        cursor = self.conn.cursor()

        # Users table
        Database.User.initTable(cursor)
        # Shifts table
        Database.Shift.initTable(cursor)

        # Linking users to workers
        # a worker could be a user but doesn't have to and the opposite is also true
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS userWorkerLink (
                userId INTEGER UNIQUE,
                workerId INTEGER UNIQUE,

                PRIMARY KEY(userId, workerId),
                FOREIGN KEY(userId) REFERENCES users(id),
                FOREIGN KEY(workerId) REFERENCES workers(id)
            )
        ''')

        # worker categories table (hours-per-week/month worker groups)
        Database.WorkerCategory.initTable(cursor)
        # Workers table
        Database.Worker.initTable(cursor)
        # Shifts preferences table
        Database.WorkerShift.initTable(cursor)
        # Schedule table (worker-day-shift assignments)
        Database.Schedule.initTable(cursor)
        self.conn.commit()

    #TODO: move all methods into their respective classes
    # User operations
    def createUser(self, username: str, password_hash: str, userType: User.UserType = User.UserType.NORMAL) -> Optional[int]:
        cursor = self.conn.cursor()
        row = cursor.execute(
            "INSERT OR IGNORE INTO users (username, passwordHash, type) VALUES (?, ?, ?) RETURNING id",
            (username, password_hash, userType)
        ).fetchone()
        self.conn.commit()

        return row['id'] if row else None

    def changeUserPassword(self, userId: int, newPasswordHash: str) -> bool:
        ''':returns: True on success'''
        cursor = self.conn.cursor()
        result = cursor.execute(
            "UPDATE users SET passwordHash = ?, initPasswordChanged = ? WHERE id = ?",
            (newPasswordHash, 1, userId))
        self.conn.commit()

        return result.rowcount > 0


    def getUser(self, username: str | None) -> Optional[Database.User]:
        if not username:
            return None

        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
        row = cursor.fetchone()
        return Database.User(row) if row else None

    def getUserById(self, userId: int) -> Optional[Dict]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM users WHERE id = ?", (userId,))
        row: Dict = cursor.fetchone()
        return row if row else None


    # Worker operations
    def getWorkers(self) -> List[Worker]:
        cursor = self.conn.cursor()
        cursor.execute('SELECT * FROM workers ORDER BY name')
        return [Database.Worker(row) for row in cursor.fetchall()]

    def getWorker(self, workerId: int) -> Optional[Worker]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM workers WHERE id = ?", (workerId,))
        row = cursor.fetchone()
        return Database.Worker(row) if row else None

    def createWorker(self, employeeNumber: int, name: str, workerCategoryId: int) -> Optional[int]:
        cursor = self.conn.cursor()
        row = cursor.execute('''
            INSERT INTO workers (employeeNumber, name, workerCategoryId)
            VALUES (?, ?, ?) RETURNING id
        ''', (employeeNumber, name, workerCategoryId)).fetchone()
        self.conn.commit()
        return row["id"] if row else None

    def updateWorker(self, workerId: int, **kwargs) -> bool:
        '''WARNING: needs checking'''
        fields = []
        values = []
        for key, value in kwargs.items():
            if key in ('name', 'employeeNumber', 'workerCategoryId'):
                fields.append(f"{key} = ?")
                values.append(value)
        if not fields:
            return False
        values.append(workerId)
        cursor = self.conn.cursor()
        cursor.execute(f"UPDATE workers SET {', '.join(fields)} WHERE id = ?", values)
        self.conn.commit()
        return True

    def deleteWorker(self, workerId: int) -> bool:
        cursor = self.conn.cursor()
        cursor.execute(f"DELETE FROM userWorkerLink WHERE workerId = ?", (workerId,))
        cursor.execute(f"DELETE FROM workerShifts WHERE workerId = ?", (workerId,))
        cursor.execute(f"DELETE FROM schedule WHERE workerId = ?", (workerId,))
        result = cursor.execute(f"DELETE FROM workers WHERE id = ?", (workerId,))
        self.conn.commit()
        return result.rowcount > 0

    # WorkerShift operations
    # TODO: could be moved into Worker class and only need shiftId
    def addWorkerShift(self, workerId: int, shiftId: int, force: bool = False, preferred: bool = False) -> bool:
        cursor = self.conn.cursor()
        try:
            result = cursor.execute('''
                INSERT OR IGNORE INTO workerShifts (workerId, shiftId, force, preferred)
                VALUES (?, ?, ?, ?)''',
                (workerId, shiftId, 1 if force else 0, 1 if preferred else 0))
        except sqlite3.IntegrityError:
            return False
        # only one shift per worker can be forced
        if result.rowcount > 0 and force:
            self.clearAllWorkerShiftForceExcept(cursor, workerId, shiftId)
        self.conn.commit()
        return result.rowcount > 0

    # TODO: could be moved into Worker class and only need shiftId
    def removeWorkerShift(self, workerId: int, shiftId: int) -> bool:
        cursor = self.conn.cursor()
        result = cursor.execute('''
            DELETE FROM workerShifts WHERE workerId = ? AND shiftId = ?''',
            (workerId, shiftId))
        self.conn.commit()
        return result.rowcount > 0

    # TODO: could be moved into Worker class and only need shiftId
    def updateWorkerShift(self, workerId: int, shiftId: int, force: bool, preferred: bool) -> bool:
        cursor = self.conn.cursor()
        result = cursor.execute('''
            UPDATE workerShifts SET force = ?, preferred = ?
            WHERE workerId = ? AND shiftId = ?''',
            (1 if force else 0, 1 if preferred else 0, workerId, shiftId))
        # only one shift per worker can be forced: clear force on all other shifts
        if result.rowcount > 0 and force:
            self.clearAllWorkerShiftForceExcept(cursor, workerId, shiftId)
        self.conn.commit()
        return result.rowcount > 0

    # TODO: could be moved into Worker class and only need shiftId
    def clearAllWorkerShiftForceExcept(self, cursor: sqlite3.Cursor, workerId: int, shiftId: int):
        cursor.execute('''
            UPDATE workerShifts SET force = 0
            WHERE workerId = ? AND shiftId != ?''',
            (workerId, shiftId))

    # Category operations
    def getCategories(self) -> List[WorkerCategory]:
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM workerCategories ORDER BY perWeek DESC, name, hours")
        return [Database.WorkerCategory(row) for row in cursor.fetchall()]

    def createCategory(self, name: str, hours: int, perWeek: bool) -> Optional[int]:
        ''':param perWeek: hours goal per week or per month'''
        cursor = self.conn.cursor()
        row = cursor.execute(
            "INSERT INTO workerCategories (name, hours, perWeek) VALUES (?, ?, ?) RETURNING id",
            (name, hours, 1 if perWeek else 0)
        ).fetchone()
        self.conn.commit()
        return row["id"] if row else None

    def updateCategory(self, categoryId: int, newName: str, newHours: int, perWeek: bool) -> bool:
        ''':return: True on success'''
        cursor = self.conn.cursor()
        result = cursor.execute(
            "UPDATE workerCategories SET name = ?, hours = ?, perWeek = ? WHERE id = ?",
            (newName, newHours, 1 if perWeek else 0, categoryId)
        )
        self.conn.commit()
        return result.rowcount > 0

    def categoryInUse(self, categoryId: int) -> bool:
        ''':return: True if at least one worker is assigned to this category'''
        cursor = self.conn.cursor()
        row = cursor.execute(
            "SELECT 1 FROM workers WHERE workerCategoryId = ? LIMIT 1", (categoryId,)
        ).fetchone()
        return row is not None

    def deleteCategory(self, categoryId: int) -> bool:
        ''':return: True on success (workers using the category must be moved first)'''
        cursor = self.conn.cursor()
        result = cursor.execute(
            "DELETE FROM workerCategories WHERE id = ?", (categoryId,)
        )
        self.conn.commit()
        return result.rowcount > 0

    # Shift operations
    def getShifts(self) -> List[Shift]:
        """ordered by shiftType, startTime"""
        cursor = self.conn.cursor()
        result = cursor.execute("SELECT * FROM shifts ORDER BY shiftType, startTime")
        return [Database.Shift(row) for row in result.fetchall()]

    def createShift(self, name: str, startTime: str, endTime: str, shiftType: Shift.ShiftType, dayType: Shift.ShiftDayType) -> Optional[int]:
        cursor = self.conn.cursor()
        row = cursor.execute("""
            INSERT INTO shifts (name, startTime, endTime, shiftType, dayType)
            VALUES (?, ?, ?, ?, ?) RETURNING id""",
            (name, startTime, endTime, shiftType, dayType)
        ).fetchone()
        self.conn.commit()
        return row["id"] if row else None

    def updateShift(self, shiftId: int, newName: str, startTime: str, endTime: str, shiftType: Shift.ShiftType, dayType: Shift.ShiftDayType) -> bool:
        ''':return: True on success'''
        cursor = self.conn.cursor()
        result = cursor.execute(
            """UPDATE shifts
            SET name = ?, startTime = ?, endTime = ?, shiftType = ?, dayType = ?
            WHERE id = ?""",
            (newName, startTime, endTime, shiftType, dayType, shiftId)
        )
        self.conn.commit()
        return result.rowcount > 0

    def deleteShift(self, shiftId: int) -> bool:
        ''':return: True on success'''
        cursor = self.conn.cursor()
        # detach the shift from worker preferences and schedule entries before deleting it
        cursor.execute("DELETE FROM workerShifts WHERE shiftId = ?", (shiftId,))
        #TODO: make sure this line doesn't cause issues
        cursor.execute("UPDATE schedule SET shiftId = NULL WHERE shiftId = ?", (shiftId,))
        result = cursor.execute("DELETE FROM shifts WHERE id = ?", (shiftId,))
        self.conn.commit()
        return result.rowcount > 0

    # Schedule operations
    def getSchedule(self, year: int, month: int) -> Database.Schedule:
        """Get schedule for a month, organized by workerId -> {date: schedule_entry}."""
        cursor = self.conn.cursor()
        return Database.Schedule(cursor, year, month)

    def getScheduleEntry(self, workerId: int, dateStr: str) -> Optional[Schedule.Entry]:
        ''':return: the schedule entry row as dict, or None if nothing is set for that day'''
        cursor = self.conn.cursor()
        row = cursor.execute("SELECT * FROM schedule WHERE workerId = ? AND date = ?",
                             (workerId, dateStr)).fetchone()
        return self.Schedule.Entry(row) if row else None

    def setScheduleEntry(self, workerId: int, dateStr: str, type: DayType,
                         shiftId: int | None = None, overrideBy = Schedule.OverrideBy.NONE) -> bool:
        ''':return: True on success'''
        cursor = self.conn.cursor()
        result = cursor.execute('''
            INSERT OR REPLACE INTO schedule (workerId, date, type, shiftId, overrideBy)
            VALUES (?, ?, ?, ?, ?)''',
            (workerId, dateStr, type, shiftId, overrideBy)
        )
        self.conn.commit()
        return result.rowcount > 0

    def deleteScheduleEntries(self, workerId: int, absenceType: DayType, startDate: date, endDate: date) -> int:
        """
        Delete all assigned days of worker within a date range.

        :return: number of entries (days) deleted
        """
        cursor = self.conn.cursor()
        result = cursor.execute(
            "DELETE FROM schedule WHERE workerId = ? AND type = ? AND date BETWEEN ? AND ?",
            (workerId, absenceType, startDate.isoformat(), endDate.isoformat())
        )
        self.conn.commit()
        return result.rowcount

    # Staffing requirements
    def getStaffingRequirements(self) -> Database.Schedule.StaffingRequirements:
        cursor = self.conn.cursor()
        result = cursor.execute("SELECT * FROM staffingRequirements ORDER BY shiftType").fetchall()
        return self.Schedule.StaffingRequirements(result)

    def setStaffingRequirement(self, shiftType: Shift.ShiftType, workersNeeded: int) -> bool:
        cursor = self.conn.cursor()
        result = cursor.execute('''
            INSERT OR REPLACE INTO staffingRequirements (shiftType, workersNeeded)
            VALUES (?, ?)
        ''', (shiftType, workersNeeded))
        self.conn.commit()
        return result.rowcount > 0

    def close(self):
        self.conn.close()
