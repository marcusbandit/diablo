from ...part import ACT, MONEY, Tool

TOOLS = (
    Tool(name="picture_make", run=".tool:picture", label="a picture", private=False, locked=False, loaded=0, busy="making a picture", does=ACT, order=920),
    Tool(name="video_make", run=".tool:video", label="a video", private=False, locked=False, loaded=0, busy="starting a video", does=MONEY,
         card=".tool:video_card", order=921),
)
