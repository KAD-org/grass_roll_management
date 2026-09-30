from odoo import models, fields, api, _
from odoo.exceptions import UserError


class GrassCutLine(models.Model):
    _name = 'grass.cut.line'
    _description = 'Grass Roll Cut Record'
    _order = 'cut_date desc, id desc'

    roll_id = fields.Many2one(
        'grass.roll',
        string='Roll',
        required=True,
        ondelete='restrict',
        index=True,
    )
    roll_name = fields.Char(
        related='roll_id.name',
        string='Roll Number',
        store=True,
    )
    sale_order_id = fields.Many2one(
        'sale.order',
        string='Sale Order',
        index=True,
    )
    sale_order_line_id = fields.Many2one(
        'sale.order.line',
        string='SO Line',
    )
    partner_id = fields.Many2one(
        'res.partner',
        string='Customer',
        index=True,
    )
    product_tmpl_id = fields.Many2one(
        'product.template',
        related='roll_id.product_tmpl_id',
        string='Grass Type',
        store=True,
    )
    product_id = fields.Many2one(
        'product.product',
        related='roll_id.product_id',
        string='Variant',
        store=True,
    )
    width = fields.Float(
        related='roll_id.width',
        string='Width (m)',
        store=True,
        digits=(10, 2),
    )
    cut_length = fields.Float(
        string='Cut Length (m)',
        required=True,
        digits=(10, 2),
    )
    calculated_area = fields.Float(
        string='Area (sqm)',
        compute='_compute_area',
        store=True,
        digits=(10, 2),
    )
    remaining_before = fields.Float(
        string='Before Cut (m)',
        digits=(10, 2),
        readonly=True,
    )
    remaining_after = fields.Float(
        string='After Cut (m)',
        digits=(10, 2),
        readonly=True,
    )
    cut_by = fields.Many2one(
        'res.users',
        string='Cut By',
        default=lambda self: self.env.uid,
        readonly=True,
    )
    cut_date = fields.Datetime(
        string='Cut Date',
        default=fields.Datetime.now,
        readonly=True,
    )
    location_id = fields.Many2one(
        'stock.location',
        related='roll_id.location_id',
        string='Location',
        store=True,
    )
    notes = fields.Text(string='Notes')
    company_id = fields.Many2one(
        related='roll_id.company_id',
        store=True,
    )

    @api.depends('cut_length', 'width')
    def _compute_area(self):
        for line in self:
            line.calculated_area = line.cut_length * line.width

    def unlink(self):
        raise UserError(_("Cut records cannot be deleted. They are part of the audit trail."))
