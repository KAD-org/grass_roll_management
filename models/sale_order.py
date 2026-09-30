from odoo import api, fields, models

from .grass_roll import GRASS_IGNORE_STOCK


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    has_grass_line = fields.Boolean(
        string='Has Grass Line',
        compute='_compute_has_grass_line',
    )

    @api.depends('order_line.is_grass_product')
    def _compute_has_grass_line(self):
        for order in self:
            order.has_grass_line = any(
                not line.display_type and line.is_grass_product
                for line in order.order_line
            )

    def action_confirm(self):
        # Validate and cut BEFORE confirmation.
        # If anything fails, Odoo rolls back the transaction and the order is not confirmed.
        # While GRASS_IGNORE_STOCK is True, skip roll assignment so sales are never blocked.
        if not GRASS_IGNORE_STOCK:
            for order in self:
                grass_lines = order.order_line.filtered(
                    lambda line: not line.display_type and line.is_grass_product
                )

                for line in grass_lines:
                    if line.grass_cut_confirmed:
                        continue

                    line._assign_best_grass_roll()

        res = super().action_confirm()

        if not GRASS_IGNORE_STOCK:
            for order in self:
                grass_lines = order.order_line.filtered(
                    lambda line: not line.display_type and line.is_grass_product
                )

                for line in grass_lines:
                    if line.grass_cut_confirmed:
                        continue

                    line._confirm_grass_cut()

        return res
