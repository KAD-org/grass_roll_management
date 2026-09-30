from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

# Temporary until real grass inventory is live: treat every roll as available
# and never block sales on missing / insufficient remaining length.
GRASS_IGNORE_STOCK = True


class GrassRoll(models.Model):
    _name = 'grass.roll'
    _description = 'Grass Roll'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name'

    name = fields.Char(
        string='Roll Number',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New'),
        tracking=True,
    )
    product_tmpl_id = fields.Many2one(
        'product.template',
        string='Grass Type',
        required=True,
        tracking=True,
    )
    product_id = fields.Many2one(
        'product.product',
        string='Variant (Type + Width)',
        required=True,
        tracking=True,
        domain="[('product_tmpl_id', '=', product_tmpl_id)]",
    )
    width = fields.Float(
        string='Width (m)',
        required=True,
        tracking=True,
        digits=(10, 2),
    )
    original_length = fields.Float(
        string='Original Length (m)',
        required=True,
        tracking=True,
        digits=(10, 2),
    )
    remaining_length = fields.Float(
        string='Remaining Length (m)',
        required=True,
        tracking=True,
        digits=(10, 2),
    )
    remaining_pct = fields.Float(
        string='Remaining %',
        compute='_compute_remaining_pct',
        store=True,
    )
    location_id = fields.Many2one(
        'stock.location',
        string='Location',
        tracking=True,
    )
    warehouse_id = fields.Many2one(
        'stock.warehouse',
        string='Warehouse',
        tracking=True,
    )
    lot_id = fields.Many2one(
        'stock.lot',
        string='Lot/Serial',
        tracking=True,
    )
    barcode = fields.Char(
        string='Barcode',
        copy=False,
        index=True,
    )
    state = fields.Selection([
        ('open', 'Open'),
        ('finished', 'Finished'),
        ('scrapped', 'Scrapped'),
    ], string='Status', default='open', required=True, tracking=True)
    min_usable_length = fields.Float(
        string='Min Usable Length (m)',
        default=0.3,
        digits=(10, 2),
    )
    cut_line_ids = fields.One2many(
        'grass.cut.line', 'roll_id', string='Cut History',
    )
    cut_count = fields.Integer(
        string='Cuts',
        compute='_compute_cut_count',
    )
    total_cut_length = fields.Float(
        string='Total Cut (m)',
        compute='_compute_cut_count',
        digits=(10, 2),
    )
    notes = fields.Text(string='Notes')
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
    )

    _barcode_unique = models.Constraint(
        'UNIQUE (barcode)',
        'Barcode must be unique per roll.',
    )
    _name_unique = models.Constraint(
        'UNIQUE (name)',
        'Roll number must be unique.',
    )

    @api.depends('remaining_length', 'original_length')
    def _compute_remaining_pct(self):
        for roll in self:
            if roll.original_length > 0:
                roll.remaining_pct = (roll.remaining_length / roll.original_length) * 100
            else:
                roll.remaining_pct = 0

    @api.depends('cut_line_ids')
    def _compute_cut_count(self):
        for roll in self:
            roll.cut_count = len(roll.cut_line_ids)
            roll.total_cut_length = sum(roll.cut_line_ids.mapped('cut_length'))

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.product_tmpl_id = self.product_id.product_tmpl_id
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
                        self.width = float(ptavs[0].product_attribute_value_id.name.split()[0])
                    except (ValueError, IndexError):
                        pass

    @api.onchange('original_length')
    def _onchange_original_length(self):
        if self.original_length and not self.remaining_length:
            self.remaining_length = self.original_length

    @api.constrains('remaining_length')
    def _check_remaining_non_negative(self):
        for roll in self:
            if roll.remaining_length < 0:
                raise ValidationError(
                    _("Roll %s: remaining length cannot be negative.") % roll.name
                )

    @api.constrains('remaining_length', 'original_length')
    def _check_remaining_vs_original(self):
        for roll in self:
            if roll.remaining_length > roll.original_length + 0.001:
                raise ValidationError(
                    _("Roll %s: remaining length (%.2f) cannot exceed original length (%.2f).")
                    % (roll.name, roll.remaining_length, roll.original_length)
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('grass.roll') or _('New')
            if 'remaining_length' not in vals and 'original_length' in vals:
                vals['remaining_length'] = vals['original_length']
            if not vals.get('barcode') and vals.get('name') and vals['name'] != _('New'):
                vals['barcode'] = vals['name']
        return super().create(vals_list)

    def write(self, vals):
        if 'remaining_length' in vals and not self.env.context.get('grass_cut_operation'):
            for roll in self:
                roll.message_post(
                    body=_("Manual remaining length change: %.2f to %.2f by %s")
                    % (roll.remaining_length, vals['remaining_length'], self.env.user.name),
                )
        return super().write(vals)

    def action_scrap(self):
        for roll in self:
            if roll.state == 'scrapped':
                raise UserError(_("Roll %s is already scrapped.") % roll.name)
            roll.write({'state': 'scrapped'})
            roll.message_post(body=_("Roll scrapped. Remaining length: %.2f m") % roll.remaining_length)

    def action_finish(self):
        for roll in self:
            roll.write({'state': 'finished'})
            roll.message_post(body=_("Roll marked as finished."))

    def action_reopen(self):
        for roll in self:
            if roll.remaining_length <= 0:
                raise UserError(_("Cannot reopen roll %s with 0 remaining length.") % roll.name)
            roll.write({'state': 'open'})
            roll.message_post(body=_("Roll reopened."))

    def _check_auto_finish(self):
        for roll in self:
            if roll.remaining_length <= roll.min_usable_length and roll.state == 'open':
                roll.with_context(grass_cut_operation=True).write({'state': 'finished'})
                roll.message_post(
                    body=_("Roll auto-finished. Remaining: %.2f m (below min usable: %.2f m)")
                    % (roll.remaining_length, roll.min_usable_length)
                )

    def execute_cut(self, cut_length, sale_order_line=None, notes=None):
        self.ensure_one()
        if self.state != 'open':
            raise UserError(
                _("Roll %s is not open for cutting (status: %s).")
                % (self.name, self.state)
            )
        if cut_length <= 0:
            raise UserError(_("Cut length must be a positive number."))
        if cut_length > self.remaining_length:
            raise UserError(
                _("Roll %s has only %.2f m remaining. Cannot cut %.2f m.")
                % (self.name, self.remaining_length, cut_length)
            )
        if sale_order_line and sale_order_line.product_id != self.product_id:
            raise UserError(
                _("Variant mismatch! SO line: %s, Roll: %s")
                % (sale_order_line.product_id.display_name,
                   self.product_id.display_name)
            )

        remaining_before = self.remaining_length
        remaining_after = remaining_before - cut_length

        cut_vals = {
            'roll_id': self.id,
            'cut_length': cut_length,
            'remaining_before': remaining_before,
            'remaining_after': remaining_after,
            'notes': notes or '',
        }
        if sale_order_line:
            cut_vals.update({
                'sale_order_id': sale_order_line.order_id.id,
                'sale_order_line_id': sale_order_line.id,
                'partner_id': sale_order_line.order_id.partner_id.id,
            })

        cut_line = self.env['grass.cut.line'].create(cut_vals)

        self.with_context(grass_cut_operation=True).write({
            'remaining_length': remaining_after,
        })

        self._check_auto_finish()
        return cut_line

    @api.model
    def suggest_roll(self, product_id, cut_length, warehouse_id=None, strategy='best_fit'):
        domain = [
            ('product_id', '=', product_id),
            ('state', '=', 'open'),
        ]
        # Until inventory is live, do not require remaining_length >= cut.
        if not GRASS_IGNORE_STOCK:
            domain.append(('remaining_length', '>=', cut_length))
        if warehouse_id:
            domain.append(('warehouse_id', '=', warehouse_id))

        if strategy == 'fifo':
            order = 'create_date asc, id asc'
        else:
            order = 'remaining_length asc, id asc'

        rolls = self.search(domain, order=order, limit=5)
        if rolls or not GRASS_IGNORE_STOCK or not warehouse_id:
            return rolls
        # Fallback: ignore warehouse filter while stock is ignored.
        return self.search([
            ('product_id', '=', product_id),
            ('state', '=', 'open'),
        ], order=order, limit=5)
