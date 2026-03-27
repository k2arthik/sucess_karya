from datetime import datetime, time, timedelta
from django.utils import timezone
from core.models import PriestAvailability, Booking, TemporarySlotLock

class SlotGeneratorService:
    @staticmethod
    def parse_date(date_str):
        """Safely parse date string into a date object."""
        if not date_str:
            return timezone.now().date()
        try:
            return datetime.strptime(date_str, '%Y-%m-%d').date()
        except (ValueError, TypeError):
            try:
                # Handle dd-mm-yyyy fallback
                return datetime.strptime(date_str, '%d-%m-%Y').date()
            except:
                return timezone.now().date()

    @staticmethod
    def generate_slots(date_str, priest=None, session_lock_token=None):
        """
        Generate a list of time slots for a given date and optionally a priest.
        Uses GlobalSettings for business hours and slot duration.
        """
        from core.utils.config import get_config
        booking_date = SlotGeneratorService.parse_date(date_str)
        now = timezone.now()
        local_now = timezone.localtime(now)
        
        # Fetch dynamic configurations
        biz_start = get_config('BUSINESS_START_TIME', '06:00')
        biz_end = get_config('BUSINESS_END_TIME', '21:00')
        slot_duration = int(get_config('SLOT_DURATION_MINUTES', 120))
        
        # Helper to convert "HH:MM" to datetime.time
        def str_to_time(s):
            try:
                return datetime.strptime(s, '%H:%M').time()
            except:
                return time(6, 0)

        start_t = str_to_time(biz_start)
        end_t = str_to_time(biz_end)

        slots = []
        
        # 1. Generate Base Business Slots (Iterate from start to end by duration)
        current_dt = datetime.combine(booking_date, start_t)
        end_dt = datetime.combine(booking_date, end_t)
        
        while current_dt + timedelta(minutes=slot_duration) <= end_dt:
            s_start = current_dt.time()
            s_end = (current_dt + timedelta(minutes=slot_duration)).time()
            
            start_str = s_start.strftime('%H:%M')
            end_str = s_end.strftime('%H:%M')
            
            # Determine Label (Morning: <12, Afternoon: 12-16, Evening: >16) - Adjust as needed
            hour = s_start.hour
            if hour < 12:
                label = "Morning Slot"
            elif 12 <= hour < 16:
                label = "Afternoon Slot"
            else:
                label = "Evening Slot"

            slot_awareness_dt = timezone.make_aware(datetime.combine(booking_date, s_start))
            is_past = slot_awareness_dt < local_now
            
            is_booked = False
            is_avail = False
            
            if priest:
                is_avail = SlotGeneratorService.check_priest_availability(priest, booking_date, s_start, s_end)
                if is_avail and not is_past:
                    is_booked = SlotGeneratorService.is_slot_booked(
                        priest, date_str, s_start, s_end, session_lock_token
                    )
            
            slots.append({
                'start': start_str,
                'end': end_str,
                'label': label,
                'available': is_avail and not is_past and not is_booked if priest else False,
                'is_past': is_past,
                'booked': is_booked
            })
            
            current_dt += timedelta(minutes=slot_duration)

        # 2. Add Priest-Specific Custom Slots (if any)
        if priest:
            avail = PriestAvailability.objects.filter(priest=priest, date=booking_date).first()
            if avail and avail.custom_slots and isinstance(avail.custom_slots, list):
                for cs in avail.custom_slots:
                    cs_start_str = cs.get('start')
                    cs_end_str = cs.get('end')
                    cs_label = cs.get('label', 'Special Slot')
                    
                    if cs_start_str and cs_end_str:
                        cs_start_t = datetime.strptime(cs_start_str, '%H:%M').time()
                        cs_end_t = datetime.strptime(cs_end_str, '%H:%M').time()
                        
                        # Avoid duplicates if custom slot exactly matches generated ones
                        fp = f"{cs_start_str}-{cs_end_str}"
                        if any(f"{s['start']}-{s['end']}" == fp for s in slots):
                            continue

                        slot_dt = timezone.make_aware(datetime.combine(booking_date, cs_start_t))
                        is_past = slot_dt < local_now
                        
                        is_booked = False
                        if not is_past:
                            is_booked = SlotGeneratorService.is_slot_booked(
                                priest, date_str, cs_start_t, cs_end_t, session_lock_token
                            )

                        slots.append({
                            'start': cs_start_str,
                            'end': cs_end_str,
                            'label': cs_label,
                            'available': not is_past and not is_booked,
                            'is_past': is_past,
                            'booked': is_booked
                        })

        # Sort slots by start time
        slots.sort(key=lambda x: x['start'])
        return slots

    @staticmethod
    def check_priest_availability(priest, booking_date, slot_start, slot_end):
        """
        Broad check: Is the priest available for the entire window [slot_start, slot_end]?
        We check if the window fits within the union of all their available ranges.
        """
        avail = PriestAvailability.objects.filter(priest=priest, date=booking_date).first()
        if not avail:
            return False
            
        # 1. Collect all available time ranges (Standard + Custom)
        available_ranges = []
        if avail.morning_available and avail.morning_start and avail.morning_end:
            available_ranges.append((avail.morning_start, avail.morning_end))
        if avail.afternoon_available and avail.afternoon_start and avail.afternoon_end:
            available_ranges.append((avail.afternoon_start, avail.afternoon_end))
        if avail.evening_available and avail.evening_start and avail.evening_end:
            available_ranges.append((avail.evening_start, avail.evening_end))
            
        if avail.custom_slots and isinstance(avail.custom_slots, list):
            for cs in avail.custom_slots:
                try:
                    c_start = datetime.strptime(cs['start'], '%H:%M').time()
                    c_end = datetime.strptime(cs['end'], '%H:%M').time()
                    available_ranges.append((c_start, c_end))
                except: continue

        if not available_ranges:
            return False

        # 2. Sort and Merge ranges to handle overlaps or contiguous segments
        available_ranges.sort()
        merged = []
        if available_ranges:
            curr_start, curr_end = available_ranges[0]
            for next_start, next_end in available_ranges[1:]:
                if next_start <= curr_end: # Overlap or contiguous
                    curr_end = max(curr_end, next_end)
                else:
                    merged.append((curr_start, curr_end))
                    curr_start, curr_end = next_start, next_end
            merged.append((curr_start, curr_end))

        # 3. Check if the slot [slot_start, slot_end] is fully contained in ANY merged range
        for m_start, m_end in merged:
            if m_start <= slot_start and slot_end <= m_end:
                return True
                    
        return False

    @staticmethod
    def is_slot_booked(priest, date_str, slot_start, slot_end, lock_token=None):
        """
        Check if a slot is already booked or held by another session.
        - Permanent blocks: payment_completed, confirmed, in_progress, pending
        - Temporary blocks: in_cart, pending_payment (only if lock is active)
        """
        booking_date = SlotGeneratorService.parse_date(date_str)
        
        # 1. Check Permanent Bookings
        permanent_conflicts = Booking.objects.filter(
            assigned_purohit=priest,
            booking_date=booking_date,
            status__in=['payment_completed', 'confirmed', 'in_progress', 'pending', 'cancelled_by_purohit'],
            start_time__lt=slot_end,
            end_time__gt=slot_start
        )
        if permanent_conflicts.exists():
            return True
            
        # 2. Check Temporary Bookings (in_cart / pending_payment)
        # These only block if they belong to ANOTHER session or if we are checking for general availability
        temp_bookings = Booking.objects.filter(
            assigned_purohit=priest,
            booking_date=booking_date,
            status__in=['in_cart', 'pending_payment'],
            start_time__lt=slot_end,
            end_time__gt=slot_start
        )
        
        # 3. Check Active Locks
        active_locks = TemporarySlotLock.objects.filter(
            priest=priest,
            date=booking_date,
            is_active=True,
            expires_at__gt=timezone.now(),
            start_time__lt=slot_end,
            end_time__gt=slot_start
        )

        # Exclusion Logic: If a lock_token is provided, we ignore bookings/locks with that token
        if lock_token:
            import uuid
            try:
                # Normalize token to string for comparison
                token_str = str(lock_token)
                # Exclude from temp bookings
                temp_bookings = temp_bookings.exclude(cart_group_id=token_str)
                # Exclude from active locks
                active_locks = active_locks.exclude(token=token_str)
            except:
                pass

        # A slot is considered 'booked' if:
        # - Any OTHER session has a temporary booking AND a matching active lock
        # - OR any session has an active lock (locks are the primary source of truth for 15-min blocks)
        
        # If any active lock exists (that isn't ours), it's booked.
        if active_locks.exists():
            return True
            
        # If a temp booking exists but NO active lock exists for it, it should NOT block.
        # However, for simplicity and safety, we treat any active lock as the blocker.
        # If there's an 'in_cart' booking but its lock expired, it's effectively free.
        
        return False
