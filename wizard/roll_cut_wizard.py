from odoo import models, fields, api, _
from odoo.exceptions import UserError


class RollCutWizard(models.TransientModel):
    _name = 'grass.roll.cut.wizard'
    _description = 'Register Grass Roll Cut'

    roll_id = fields.Many2one(
        'grass.roll',
        string='Roll',
        required=True,
        domain="[('state', '=', 'open')]",
    )
    product_id = fields.Many2one(
        'product.product',
        related='roll_id.product_id',
        string='Variant',
        readonly=True,
    )
    width = fields.Float(
        related='roll_id.width',
        string='Width (m)',
        readonly=True,
    )
    remaining_length = fields.Float(
        related='roll_id.remaining_length',
        string='Remaining (m)',
        readonly=True,
    )
    cut_length = fields.Float(
        string='Cut Length (m)',
        required=True,
        digits=(10, 2),
    )
    calculated_area = fields.Float(
        string='Area (sqm)',
        compute='_compute_area',
        digits=(10, 2),
    )
    partner_id = fields.Many2one(
        'res.partner',
        string='Customer (optional)',
    )
    sale_order_id = fields.Many2one(
        'sale.order',
        string='Sale Order (optional)',
    )
    pos_order_id = fields.Many2one(
        'pos.order',
        string='POS Order (optional)',
    )
    notes = fields.Text(string='Notes')

    @api.depends('cut_length', 'width')
    def _compute_area(self):
        for wiz in self:
            wiz.calculated_area = wiz.cut_length * wiz.width

    @api.onchange('pos_order_id')
    def _onchange_pos_order(self):
        if self.pos_order_id and self.pos_order_id.partner_id:
            self.partner_id = self.pos_order_id.partner_id

    @api.onchange('sale_order_id')
    def _onchange_sale_order(self):
        if self.sale_order_id and self.sale_order_id.partner_id:
            self.partner_id = self.sale_order_id.partner_id

    def action_confirm_cut(self):
        self.ensure_one()
        if not self.roll_id:
            raise UserError(_("Please select a roll."))
        if self.cut_length <= 0:
            raise UserError(_("Cut length must be positive."))
        if self.cut_length > self.roll_id.remaining_length:
            raise UserError(
                _("Roll %s has only %.2f m remaining. Cannot cut %.2f m.")
                % (self.roll_id.name, self.roll_id.remaining_length, self.cut_length)
            )

        notes = self.notes or ''
        if self.pos_order_id:
            pos_ref = self.pos_order_id.pos_reference or self.pos_order_id.name
            notes = ("POS: %s\n%s" % (pos_ref, notes)).strip()

        cut_vals = {
            'roll_id': self.roll_id.id,
            'cut_length': self.cut_length,
            'remaining_before': self.roll_id.remaining_length,
            'remaining_after': self.roll_id.remaining_length - self.cut_length,
            'partner_id': self.partner_id.id if self.partner_id else False,
            'sale_order_id': self.sale_order_id.id if self.sale_order_id else False,
            'notes': notes,
        }

        self.env['grass.cut.line'].create(cut_vals)

        self.roll_id.with_context(grass_cut_operation=True).write({
            'remaining_length': self.roll_id.remaining_length - self.cut_length,
        })
        self.roll_id._check_auto_finish()

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'grass.roll',
            'res_id': self.roll_id.id,
            'view_mode': 'form',
            'target': 'current',
        }
