from decimal import Decimal
from typing import Annotated

from pydantic import Field, PlainSerializer

MoneyOut = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.4f}", return_type=str)]
Amount = Annotated[Decimal, Field(gt=0, max_digits=19, decimal_places=4)]
