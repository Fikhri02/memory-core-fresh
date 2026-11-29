using Api.Data;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;

namespace Api.Controllers;

[ApiController]
[Route("api/orders")]
public class OrdersController : ControllerBase
{
    private readonly OrderRepository _repo;

    public OrdersController(OrderRepository repo)
    {
        _repo = repo;
    }

    [Authorize]
    [HttpGet("{id:int}")]
    public IActionResult Get(int id)
    {
        var order = _repo.Find(id);
        return order is null ? NotFound() : Ok(order);
    }

    [HttpPost("{id:int}/cancel")]
    public IActionResult Cancel(int id)
    {
        _repo.Cancel(id);
        return NoContent();
    }
}
