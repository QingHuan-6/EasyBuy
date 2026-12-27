"""将购物车工具映射到与页面操作共用的交易逻辑。"""

from pydantic import BaseModel, model_validator

from app import commerce

from .base import Definition, Identifier, NoArgs, Quantity


class AddCartItem(BaseModel):
    product_id: Identifier
    sku_id: str | None = None
    quantity: Quantity = 1


class CartItemKey(BaseModel):
    cart_item_id: Identifier


class UpdateCartItem(CartItemKey):
    selected: bool | None = None
    quantity: Quantity | None = None

    @model_validator(mode="after")
    def has_changes(self):
        """允许显式传入 selected=False 取消勾选，仅两个字段都缺失时拒绝更新。"""
        if self.selected is None and self.quantity is None:
            raise ValueError("请指定数量或选中状态")
        return self


def change(method):
    """绑定增删改方法。新增使用商品 ID，修改和删除使用购物车条目 ID。"""

    def handle(d, aid, args):
        return commerce.change_cart(d, aid, method, args, args.get("cart_item_id", ""))

    return handle


TOOLS = {
    "get_cart": Definition(NoArgs, lambda d, aid, args: commerce.cart(d, aid)),
    "add_cart_item": Definition(AddCartItem, change("POST")),
    "update_cart_item": Definition(UpdateCartItem, change("PATCH")),
    "delete_cart_item": Definition(CartItemKey, change("DELETE")),
    "preview_discount": Definition(
        NoArgs, lambda d, aid, args: commerce.discounts(d, aid)
    ),
    "checkout": Definition(NoArgs, lambda d, aid, args: commerce.checkout(d, aid)),
}
