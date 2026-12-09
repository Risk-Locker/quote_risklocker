"""Isolated Non-Motor portal package.

This package binds strictly to NON_MOTOR_DATABASE_URL and migrations_non_motor/.
It must never import Motor ORM models, Motor DB sessions, or Motor domain services.
"""
