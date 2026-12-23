from ...part import ACT, READ, Tool

TOOLS = (
    Tool(name="parcels", does=READ, looks=True, brings="a mail you received", run=".panel:call", label="parcels", private=True, locked=False, loaded=0, order=780),
    Tool(name="parcels_show", does=READ, run=".panel:call", label="parcels show", private=True, locked=False, loaded=0, order=790),
    Tool(name="parcel_forget", does=ACT, run=".panel:call", label="parcel forget", private=False, locked=False, loaded=0,
         refreshes="parcels", order=800),
)
