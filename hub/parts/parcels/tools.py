from ...part import Tool

TOOLS = (
    Tool(name="parcels", run="...modules.parcels:call", label="parcels", private=True, locked=False, loaded=0, order=780),
    Tool(name="parcels_show", run="...modules.parcels:call", label="parcels show", private=True, locked=False, loaded=0, order=790),
    Tool(name="parcel_forget", run="...modules.parcels:call", label="parcel forget", private=False, locked=False, loaded=0,
         refreshes="parcels", order=800),
)
