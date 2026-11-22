from pydantic import BaseModel, Field

class MessageItem(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=3000)
    session_id: str = Field(min_length=8, max_length=100)
    stream: bool = True
    history: list[MessageItem] = []

class CartMutation(BaseModel):
    product_id: str = Field(min_length=1, max_length=32)
    quantity: int = Field(default=1, ge=1, le=20)
