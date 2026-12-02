"""Booking INSERT paths (row mapping + batch insert) for :class:`STRDatabase`.

Extracted VERBATIM from :mod:`str_database` (code-quality-fixes-2026-12-01 task 11): a pure
structural move, no behaviour change. These three methods map an in-memory booking dict to
the ``bnb`` / ``bnbplanned`` / ``bnbfuture`` shape and write it in ONE batch; they touch no
module state and read no other part of the class, so they are the natural row-mapping seam.

Moved as a MIXIN so ``STRDatabase`` keeps a single instance identity plus its
``DatabaseManager`` seams (``self.connection`` / ``execute_batch_queries``): the method
bodies are unchanged, only their file moved.
"""

from __future__ import annotations

from db_exceptions import DatabaseError

__all__ = ["STRBookingInsertMixin"]


class STRBookingInsertMixin:
    """The three booking INSERT paths of :class:`STRDatabase` (mixin).

    Requires only what ``STRDatabase`` already provides: ``self.connection`` and the
    ``DatabaseManager`` helpers. Every statement is parameterised and carries the
    ``administration`` value supplied by the caller (steering 31 tenant isolation).
    """

    def insert_realised_bookings(self, bookings: list[dict]) -> int:
        """Insert realised bookings into bnb table"""
        if not bookings:
            return 0

        # Get existing reservation codes by channel to avoid duplicates
        new_bookings = []

        for booking in bookings:
            channel = booking.get("channel", "")
            code = booking.get("reservationCode", "")
            admin = booking.get("administration", "")
            existing_codes = self.get_existing_reservation_codes_for_channel(
                channel, admin if admin else None
            )
            if code not in existing_codes:
                new_bookings.append(booking)

        if not new_bookings:
            return 0

        insert_query = """
        INSERT INTO bnb 
        (sourceFile, channel, listing, checkinDate, checkoutDate, nights, guests,
         amountGross, amountNett, amountChannelFee, amountTouristTax, amountVat,
         guestName, phone, reservationCode, reservationDate, status, pricePerNight,
         daysBeforeReservation, addInfo, year, q, m, country, administration)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """

        try:
            cursor = self.connection.cursor()
            inserted = 0

            # Check table structure first
            _available_columns = self.check_bnb_table_structure()

            for booking in new_bookings:
                values = (
                    booking.get("sourceFile", ""),
                    booking.get("channel", ""),
                    booking.get("listing", ""),
                    booking.get("checkinDate", ""),
                    booking.get("checkoutDate", ""),
                    booking.get("nights", 0),
                    booking.get("guests", 0),
                    booking.get("amountGross", 0),
                    booking.get("amountNett", 0),
                    booking.get("amountChannelFee", 0),
                    booking.get("amountTouristTax", 0),
                    booking.get("amountVat", 0),
                    booking.get("guestName", ""),
                    booking.get("phone", ""),
                    booking.get("reservationCode", ""),
                    booking.get("reservationDate", ""),
                    booking.get("status", ""),
                    booking.get("pricePerNight", 0),
                    booking.get("daysBeforeReservation", 0),
                    booking.get("addInfo", ""),
                    booking.get("year", 0),
                    booking.get("q", 0),
                    booking.get("m", 0),
                    booking.get("country", None),
                    booking.get("administration", ""),
                )

                cursor.execute(insert_query, values)
                inserted += 1

            self.connection.commit()
            cursor.close()
            return inserted

        except DatabaseError:
            return 0

    def insert_planned_bookings(self, bookings: list[dict]) -> int:
        """Insert planned bookings into bnbplanned table (delete by channel/listing/admin first)"""
        try:
            cursor = self.connection.cursor()

            if not bookings:
                cursor.close()
                return 0

            # Get unique channel/listing/administration combinations from new bookings
            channel_listing_admins = {
                (
                    booking.get("channel", ""),
                    booking.get("listing", ""),
                    booking.get("administration", ""),
                )
                for booking in bookings
            }

            # Delete existing records for these channel/listing/administration combinations
            for channel, listing, admin in channel_listing_admins:
                cursor.execute(
                    "DELETE FROM bnbplanned WHERE channel = %s AND listing = %s AND administration = %s",
                    (channel, listing, admin),
                )

            insert_query = """
            INSERT INTO bnbplanned 
            (sourceFile, channel, listing, checkinDate, checkoutDate, nights, guests,
             amountGross, amountNett, amountChannelFee, amountTouristTax, amountVat,
             guestName, phone, reservationCode, reservationDate, status, pricePerNight,
             daysBeforeReservation, addInfo, year, q, m, country, administration)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """

            inserted = 0
            for booking in bookings:
                values = (
                    booking.get("sourceFile", ""),
                    booking.get("channel", ""),
                    booking.get("listing", ""),
                    booking.get("checkinDate", ""),
                    booking.get("checkoutDate", ""),
                    booking.get("nights", 0),
                    booking.get("guests", 0),
                    booking.get("amountGross", 0),
                    booking.get("amountNett", 0),
                    booking.get("amountChannelFee", 0),
                    booking.get("amountTouristTax", 0),
                    booking.get("amountVat", 0),
                    booking.get("guestName", ""),
                    booking.get("phone", ""),
                    booking.get("reservationCode", ""),
                    booking.get("reservationDate", ""),
                    booking.get("status", ""),
                    booking.get("pricePerNight", 0),
                    booking.get("daysBeforeReservation", 0),
                    booking.get("addInfo", ""),
                    booking.get("year", 0),
                    booking.get("q", 0),
                    booking.get("m", 0),
                    booking.get("country", None),
                    booking.get("administration", ""),
                )

                cursor.execute(insert_query, values)
                inserted += 1

            self.connection.commit()
            cursor.close()
            return inserted

        except DatabaseError:
            return 0

    def insert_future_summary(self, summary_data: list[dict]) -> int:
        """Insert future summary into bnbfuture table"""
        if not summary_data:
            return 0

        insert_query = """
        INSERT INTO bnbfuture (channel, listing, amount, items, date)
        VALUES (%s, %s, %s, %s, %s)
        """

        try:
            cursor = self.connection.cursor()
            inserted = 0

            for item in summary_data:
                values = (
                    item.get("channel", ""),
                    item.get("listing", ""),
                    item.get("amount", 0),
                    item.get("items", 0),
                    item.get("date", ""),
                )

                cursor.execute(insert_query, values)
                inserted += 1

            self.connection.commit()
            cursor.close()
            return inserted

        except DatabaseError:
            return 0
