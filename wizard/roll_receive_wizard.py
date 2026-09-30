from odoo import models, fields, api, _
from odoo.exceptions import UserError


class RollReceiveWizard(models.TransientModel):
    _name = 'grass.roll.receive.wizard'
    _description = 'Receive Grass Rolls Wizard'

    product_id = fields.Many2one(
        'product.product',
        string='Product Variant (Type + Width)',
        required=True,
    )
    product_tmpl_id = fields.Many2one(
        'product.template',
        string='Grass Type',
        related='product_id.product_tmpl_id',
    )
    width = fields.Float(
        string='Width (m)',
        digits=(10, 2),
    )
    roll_length = fields.Float(
        string='Length per Roll (m)',
        required=True,
        default=25.0,
        digits=(10, 2),
    )
    quantity = fields.Integer(
        string='Number of Rolls',
        required=True,
        default=1,
    )
    warehouse_id = fields.Many2one(
        'stock.warehouse',
        string='Warehouse',
        default=lambda self: self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1
        ),
    )
    location_id = fields.Many2one(
        'stock.location',
        string='Location',
    )

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            width_attr = self.env.ref(
                'grass_roll_management.product_attribute_width',
                raise_if_not_found=False,
            )
            if width_attr:
                ptavs = self.product_id.product_template_attribute_value_ids.filtered(
                    lambda v: v.attribute_id == width_attr
                )
                if ptavs:
                    try:
                        self.width = float(
                            ptavs[0].product_attribute_value_id.name.strip().split()[0]
                        )
                    except (ValueError, IndexError):
                        pass

    @api.onchange('warehouse_id')
    def _onchange_warehouse_id(self):
        if self.warehouse_id:
            self.location_id = self.warehouse_id.lot_stock_id

    def action_create_rolls(self):
        self.ensure_one()
        if self.quantity <= 0:
            raise UserError(_("Number of rolls must be at least 1."))
        if self.roll_length <= 0:
            raise UserError(_("Roll length must be positive."))
        if not self.width or self.width <= 0:
            raise UserError(_("Width must be positive."))

        Roll = self.env['grass.roll']
        created_rolls = Roll

        for _i in range(self.quantity):
            roll = Roll.create({
                'product_tmpl_id': self.product_tmpl_id.id,
                'product_id': self.product_id.id,
                'width': self.width,
                'original_length': self.roll_length,
                'remaining_length': self.roll_length,
                'warehouse_id': self.warehouse_id.id if self.warehouse_id else False,
                'location_id': self.location_id.id if self.location_id else False,
            })
            created_rolls |= roll

        action = self.env['ir.actions.act_window']._for_xml_id(
            'grass_roll_management.action_grass_roll'
        )
        if len(created_rolls) == 1:
            action['views'] = [(False, 'form')]
            action['res_id'] = created_rolls.id
        else:
            action['domain'] = [('id', 'in', created_rolls.ids)]
        return action
