import logging

import discord

logger = logging.getLogger(__name__)


class ConfirmSummaryView(discord.ui.View):
    def __init__(self, proposer_id: int, timeout: float = 300):
        super().__init__(timeout=timeout)
        self.proposer_id = proposer_id
        self.approved: bool | None = None
        self.message: discord.Message | None = None

    @discord.ui.button(label="發布摘要", style=discord.ButtonStyle.success)
    async def publish_summary(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self._finish(interaction, approved=True)

    @discord.ui.button(label="不發布", style=discord.ButtonStyle.secondary)
    async def discard_summary(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self._finish(interaction, approved=False)

    async def _finish(self, interaction: discord.Interaction, approved: bool) -> None:
        if interaction.user.id != self.proposer_id:
            await interaction.response.send_message(
                "只有提議者可以選擇是否發布摘要。", ephemeral=True
            )
            return
        if self.approved is not None:
            await interaction.response.send_message(
                "這份摘要已經有處理結果。", ephemeral=True
            )
            return

        self.approved = approved
        for item in self.children:
            item.disabled = True
        self.stop()
        try:
            await interaction.response.edit_message(view=self)
        except discord.HTTPException:
            logger.exception("Could not update the completed summary confirmation.")

    async def on_timeout(self) -> None:
        for item in self.children:
            item.disabled = True
        if self.message is None:
            return
        try:
            await self.message.edit(view=self)
        except discord.HTTPException:
            logger.exception("Could not disable expired summary confirmation buttons.")
