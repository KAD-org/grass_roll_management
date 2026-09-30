from odoo import models, fields, api, _
from odoo.exceptions import UserError

from .grass_roll import GRASS_IGNORE_STOCK

# Shown as available length while inventory tracking is paused.
_UNLIMITED_AVAILABLE_M = 99999.0


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    is_grass_product = fields.Boolean(
        string='Is Grass Product',
        compute='_compute_is_grass_product',
        store=True, 
    )

    grass_cut_length = fields.Float(
        string='Cut Length (m)',
        digits=(10, 2),
    )

    grass_width = fields.Float(
        string='Width (m)',
        compute='_compute_grass_width',
        store=True,
        digits=(10, 2),
    )

    grass_area = fields.Float(
        string='Area (sqm)',
        compute='_compute_grass_area',
        store=True,
        digits=(10, 2),
    )

    grass_roll_id = fields.Many2one(
        'grass.roll',
        string='Assigned Roll',
        readonly=True,
    )

    grass_suggested_roll_ids = fields.Many2many(
        'grass.roll',
        string='Suggested Rolls',
        compute='_compute_suggested_rolls',
    )

    grass_cut_confirmed = fields.Boolean(
        string='Cut Confirmed',
        default=False,
        readonly=True,
    )

    grass_cut_line_id = fields.Many2one(
        'grass.cut.line',
        string='Cut Record',
        readonly=True,
    )

    grass_physical_available_length = fields.Float(
        string='Physical Available (m)',
        compute='_compute_grass_availability',
        digits=(10, 2),
    )

    grass_pending_quotation_length = fields.Float(
        string='Pending Quotations (m)',
        compute='_compute_grass_availability',
        digits=(10, 2),
    )

    grass_practical_available_length = fields.Float(
        string='Practical Available (m)',
        compute='_compute_grass_availability',
        digits=(10, 2),
    )

    def _get_width_attribute(self):
        return self.env.ref(
            'grass_roll_management.product_attribute_width',
            raise_if_not_found=False,
        )

    def _get_product_width(self, product):
        width_attr = self._get_width_attribute()
        if not width_attr or not product:
            return 0.0

        ptavs = product.product_template_attribute_value_ids.filtered(
            lambda value: value.attribute_id == width_attr
        )

        if not ptavs:
            return 0.0

        raw_value = ptavs[0].product_attribute_value_id.name or ''

        try:
            return float(raw_value.strip().split()[0])
        except (ValueError, IndexError):
            return 0.0

    def _is_product_grass(self, product):
        width_attr = self._get_width_attribute()
        if not width_attr or not product:
            return False

        return bool(product.product_tmpl_id.attribute_line_ids.filtered(
            lambda line: line.attribute_id == width_attr
        ))

    @api.depends('product_id', 'product_id.product_tmpl_id')
    def _compute_is_grass_product(self):
        for line in self:
            line.is_grass_product = line._is_product_grass(line.product_id)

    @api.depends('product_id')
    def _compute_grass_width(self):
        for line in self:
            line.grass_width = line._get_product_width(line.product_id)

    @api.depends('grass_cut_length', 'grass_width')
    def _compute_grass_area(self):
        for line in self:
            line.grass_area = line.grass_cut_length * line.grass_width

    @api.depends('product_id', 'grass_cut_length', 'order_id.warehouse_id')
    def _compute_suggested_rolls(self):
        Roll = self.env['grass.roll']

        for line in self:
            if line.is_grass_product and line.product_id and line.grass_cut_length > 0:
                warehouse_id = line.order_id.warehouse_id.id if line.order_id.warehouse_id else None
                line.grass_suggested_roll_ids = Roll.suggest_roll(
                    product_id=line.product_id.id,
                    cut_length=line.grass_cut_length,
                    warehouse_id=warehouse_id,
                    strategy='best_fit',
                )
            else:
                line.grass_suggested_roll_ids = False

    @api.depends(
        'product_id',
        'grass_cut_length',
        'grass_width',
        'grass_cut_confirmed',
        'order_id.state',
        'order_id.warehouse_id',
    )
    def _compute_grass_availability(self):
        Roll = self.env['grass.roll']
        SaleOrderLine = self.env['sale.order.line']

        for line in self:
            line.grass_physical_available_length = 0.0
            line.grass_pending_quotation_length = 0.0
            line.grass_practical_available_length = 0.0

            if not line.product_id or not line.is_grass_product:
                continue

            warehouse_id = line.order_id.warehouse_id.id if line.order_id.warehouse_id else False

            roll_domain = [
                ('product_id', '=', line.product_id.id),
                ('state', '=', 'open'),
            ]
            if warehouse_id:
                roll_domain.append(('warehouse_id', '=', warehouse_id))

            open_rolls = Roll.search(roll_domain)
            physical_available = sum(open_rolls.mapped('remaining_length'))

            pending_domain = [
                ('order_id.state', 'in', ['draft', 'sent']),
                ('product_id', '=', line.product_id.id),
                ('is_grass_product', '=', True),
                ('grass_cut_confirmed', '=', False),
                ('grass_cut_length', '>', 0),
                ('display_type', '=', False),
            ]
            if warehouse_id:
                pending_domain.append(('order_id.warehouse_id', '=', warehouse_id))

            if line._origin and line._origin.id:
                pending_domain.append(('id', '!=', line._origin.id))

            other_pending_lines = SaleOrderLine.search(pending_domain)
            pending_length = sum(other_pending_lines.mapped('grass_cut_length'))

            if (
                line.order_id.state in ('draft', 'sent')
                and not line.grass_cut_confirmed
                and line.grass_cut_length > 0
            ):
                pending_length += line.grass_cut_length

            if GRASS_IGNORE_STOCK:
                # Always show rolls as available until inventory goes live.
                physical_available = max(physical_available, _UNLIMITED_AVAILABLE_M)
                pending_length = 0.0

            line.grass_physical_available_length = physical_available
            line.grass_pending_quotation_length = pending_length
            line.grass_practical_available_length = physical_available - pending_length

    @api.onchange('product_id')
    def _onchange_product_id_grass(self):
        for line in self:
            if line._is_product_grass(line.product_id):
                line.grass_width = line._get_product_width(line.product_id)
                if line.grass_cut_length > 0 and line.grass_width > 0:
                    line.grass_area = line.grass_cut_length * line.grass_width
                    line.product_uom_qty = line.grass_area
            else:
                line.grass_cut_length = 0.0
                line.grass_width = 0.0
                line.grass_area = 0.0
                line.grass_roll_id = False
                line.grass_cut_confirmed = False
                line.grass_cut_line_id = False

            line._compute_grass_availability()

    @api.onchange('grass_cut_length')
    def _onchange_grass_cut_length(self):
        for line in self:
            if line.is_grass_product and line.grass_cut_length > 0:
                line.grass_width = line._get_product_width(line.product_id)
                line.grass_area = line.grass_cut_length * line.grass_width

                if line.grass_area > 0:
                    line.product_uom_qty = line.grass_area

                if line.product_id and line.grass_cut_length > 0:
                    warehouse_id = line.order_id.warehouse_id.id if line.order_id.warehouse_id else None
                    suggested_rolls = self.env['grass.roll'].suggest_roll(
                        product_id=line.product_id.id,
                        cut_length=line.grass_cut_length,
                        warehouse_id=warehouse_id,
                        strategy='best_fit',
                    )
                    line.grass_roll_id = suggested_rolls[:1].id if suggested_rolls else False

            line._compute_grass_availability()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            product = self.env['product.product'].browse(vals.get('product_id')) if vals.get('product_id') else False
            cut_length = vals.get('grass_cut_length')

            if product and cut_length and cut_length > 0:
                temp_line = self.new({'product_id': product.id})
                if temp_line._is_product_grass(product):
                    width = temp_line._get_product_width(product)
                    vals['product_uom_qty'] = cut_length * width

        return super().create(vals_list)

    def write(self, vals):
        res = super().write(vals)

        if self.env.context.get('skip_grass_qty_sync'):
            return res

        fields_that_need_sync = {'product_id', 'grass_cut_length'}

        if fields_that_need_sync.intersection(vals.keys()):
            for line in self:
                if (
                    line.order_id.state in ('draft', 'sent')
                    and line.is_grass_product
                    and line.grass_cut_length > 0
                    and line.grass_width > 0
                ):
                    area = line.grass_cut_length * line.grass_width
                    if area > 0 and abs(line.product_uom_qty - area) > 0.001:
                        line.with_context(skip_grass_qty_sync=True).write({
                            'product_uom_qty': area,
                        })

        return res

    def _assign_best_grass_roll(self):
        for line in self:
            if not line.is_grass_product:
                continue

            if not line.grass_cut_length or line.grass_cut_length <= 0:
                raise UserError(
                    _("Please enter a cut length for grass product %s.")
                    % line.product_id.display_name
                )

            if line.grass_cut_confirmed:
                continue

            warehouse_id = line.order_id.warehouse_id.id if line.order_id.warehouse_id else None

            rolls = self.env['grass.roll'].suggest_roll(
                product_id=line.product_id.id,
                cut_length=line.grass_cut_length,
                warehouse_id=warehouse_id,
                strategy='best_fit',
            )

            if not rolls:
                if GRASS_IGNORE_STOCK:
                    # Do not block the sale while inventory is not tracked.
                    continue
                raise UserError(
                    _("No available grass roll found for %s with at least %.2f meters remaining.")
                    % (line.product_id.display_name, line.grass_cut_length)
                )

            line.grass_roll_id = rolls[0]

    def _confirm_grass_cut(self):
        for line in self:
            if not line.is_grass_product:
                continue

            if line.grass_cut_confirmed:
                continue

            if GRASS_IGNORE_STOCK:
                # Skip physical roll deduction until inventory is live.
                continue

            if not line.grass_roll_id:
                line._assign_best_grass_roll()

            if not line.grass_roll_id:
                raise UserError(
                    _("No roll assigned for grass product %s.")
                    % line.product_id.display_name
                )

            cut_line = line.grass_roll_id.execute_cut(
                cut_length=line.grass_cut_length,
                sale_order_line=line,
            )

            line.write({
                'grass_cut_confirmed': True,
                'grass_cut_line_id': cut_line.id,
            })

    def action_assign_suggested_roll(self):
        for line in self:
            line._assign_best_grass_roll()

    def action_confirm_cut(self):
        for line in self:
            line._confirm_grass_cut()
