"""Botni ishga tushirish: python main.py"""
import logging

from clearbot.app import main

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        logging.info("🛑 Bot stopped by user")
    except Exception as e:
        logging.exception(f"❌ Fatal error: {e}")
