from ...part import Module, Pack, Part, Reply, Room
from .settings import SETTINGS
from .tools import TOOLS


def trained():
    from . import workout

    return workout.used()


PART = Part(
    id="workout",
    title="Workouts",
    order=280,
    modules=(Module("workout", ".workout", order=10, today=10),),
    tools=TOOLS,
    charter=".charter:CHARTER",
    offers={"cardwords": ".cardwords"},
    hooks={"awaits his line": ".said:awaits", "packs needed": ".packs:needed", "already done": ".reminded:already", "day records": ".records:since"},
    packs=(
        Pack(
            name="health",
            what="training, sleep, steps and other health numbers",
            when="the line is about training, exercise, sleep, steps, weight or his body, or reports a set he did, like a number of reps or I did some of these",
            tools=("workout_*", "health_*"),
            text=".charter:pack",
            order=50,
        ),
    ),
    rooms=(
        Room(
            id="workout", name="Workout", icon="dumbbell", accent="#3fd6b8", panels=("workout",), position=1,
            brief=(
                "Training: anything he says here about sets, reps or a session is something to log with workout_log;"
                " questions go to workout_stats. Suggest the next session from the history."
            ),
        ),
    ),
    used=trained,
    settings=SETTINGS,
    routes=".routes:router",
    writable=(("POST", "/v1/resolve"),),
    keys=("workout",),
    replies=(Reply(".said:carded", 80),),
)
